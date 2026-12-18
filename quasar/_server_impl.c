#include "_server_impl.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <signal.h>
#include <time.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
 
#ifdef __linux__
#include <sys/epoll.h>
#include <sys/sendfile.h>
#endif
 
#ifdef __APPLE__
#include <sys/event.h>
#include <sys/uio.h>
#endif
 
/* Forward declaration of Python callback */
extern int handle_connection_wrapper(Connection* conn, Server* server);
 
/* ===== Utility Functions ===== */
 
uint64_t get_monotonic_time_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}
 
void set_nonblocking(int fd) {
    int flags = fcntl(fd, F_GETFL, 0);
    fcntl(fd, F_SETFL, flags | O_NONBLOCK);
}
 
void set_tcp_nodelay(int fd, int enable) {
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &enable, sizeof(enable));
}
 
void set_tcp_fastopen(int fd, int queue_size) {
#ifdef TCP_FASTOPEN
    setsockopt(fd, IPPROTO_TCP, TCP_FASTOPEN, &queue_size, sizeof(queue_size));
#endif
}
 
/* ===== Connection Pool ===== */
 
Connection* connection_pool_acquire(ConnectionPool* pool) {
    pthread_mutex_lock(&pool->lock);
    
    Connection* conn = pool->free_list;
    if (conn) {
        pool->free_list = conn->next;
        pthread_mutex_unlock(&pool->lock);
        
        connection_reset(conn);
        atomic_fetch_add_u32(&pool->active_count, 1, ATOMIC_RELAXED);
        return conn;
    }
    
    pthread_mutex_unlock(&pool->lock);
    
    /* Allocate new connection */
    conn = (Connection*)calloc(1, sizeof(Connection));
    conn->arena = arena_create();
    
    atomic_fetch_add_u32(&pool->total_created, 1, ATOMIC_RELAXED);
    atomic_fetch_add_u32(&pool->active_count, 1, ATOMIC_RELAXED);
    
    return conn;
}
 
void connection_pool_release(ConnectionPool* pool, Connection* conn) {
    atomic_fetch_add_u32(&pool->active_count, -1, ATOMIC_RELAXED);
    
    pthread_mutex_lock(&pool->lock);
    conn->next = pool->free_list;
    pool->free_list = conn;
    pthread_mutex_unlock(&pool->lock);
}
 
void connection_reset(Connection* conn) {
    conn->state = CONN_STATE_READING_HEADERS;
    conn->recv_len = 0;
    conn->recv_pos = 0;
    conn->send_len = 0;
    conn->send_pos = 0;
    conn->request_complete = 0;
    conn->last_activity = get_monotonic_time_ms();
    
    arena_reset(conn->arena);
    memset(&conn->request, 0, sizeof(HTTPRequest));
}
 
/* ===== Server Management ===== */
 
Server* server_create(ServerConfig* config) {
    Server* server = (Server*)calloc(1, sizeof(Server));
    memcpy(&server->config, config, sizeof(ServerConfig));
    
    server->listen_fd = -1;
    server->num_workers = config->workers;
    server->shutdown = 0;
    
    /* Initialize connection pool */
    pthread_mutex_init(&server->conn_pool.lock, NULL);
    
    if (config->preallocate_connections) {
        for (int i = 0; i < 1000; i++) {
            Connection* conn = (Connection*)calloc(1, sizeof(Connection));
            conn->arena = arena_create();
            conn->next = server->conn_pool.free_list;
            server->conn_pool.free_list = conn;
        }
    }
    
    return server;
}
 
int server_bind_and_listen(Server* server) {
    /* Create socket */
    server->listen_fd = socket(AF_INET, SOCK_STREAM, 0);
    if (server->listen_fd < 0) {
        return -1;
    }
    
    /* Set socket options */
    int opt = 1;
    setsockopt(server->listen_fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
    
    if (server->config.so_reuseport) {
#ifdef SO_REUSEPORT
        setsockopt(server->listen_fd, SOL_SOCKET, SO_REUSEPORT, &opt, sizeof(opt));
#endif
    }
    
    if (server->config.tcp_fastopen) {
        set_tcp_fastopen(server->listen_fd, 5);
    }
    
#ifdef TCP_DEFER_ACCEPT
    if (server->config.tcp_defer_accept) {
        int timeout = 1;
        setsockopt(server->listen_fd, IPPROTO_TCP, TCP_DEFER_ACCEPT, &timeout, sizeof(timeout));
    }
#endif
    
    /* Bind */
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(server->config.port);
    
    if (strcmp(server->config.host, "0.0.0.0") == 0) {
        addr.sin_addr.s_addr = INADDR_ANY;
    } else {
        inet_pton(AF_INET, server->config.host, &addr.sin_addr);
    }
    
    if (bind(server->listen_fd, (struct sockaddr*)&addr, sizeof(addr)) < 0) {
        close(server->listen_fd);
        return -1;
    }
    
    /* Listen */
    if (listen(server->listen_fd, server->config.backlog) < 0) {
        close(server->listen_fd);
        return -1;
    }
    
    set_nonblocking(server->listen_fd);
    
    return 0;
}
 
/* ===== Worker Thread ===== */
 
static void* worker_thread(void* arg) {
    void** args = (void**)arg;
    Worker* worker = (Worker*)args[0];
    Server* server = (Server*)args[1];
    
    worker->running = 1;
    
    /* Platform-specific event loop */
#ifdef __linux__
    event_loop_epoll(worker, server);
#elif defined(__APPLE__) || defined(__FreeBSD__)
    event_loop_kqueue(worker, server);
#else
    event_loop_select(worker, server);
#endif
    
    worker->running = 0;
    free(args);
    return NULL;
}
 
int server_start_workers(Server* server) {
    for (int i = 0; i < server->num_workers; i++) {
        Worker* worker = &server->workers[i];
        worker->worker_id = i;
        
        /* Create event fd */
#ifdef __linux__
        worker->event_fd = epoll_create1(0);
        
        /* Add listen socket to epoll */
        struct epoll_event ev;
        ev.events = EPOLLIN | EPOLLET;
        ev.data.ptr = NULL; /* NULL indicates listen socket */
        epoll_ctl(worker->event_fd, EPOLL_CTL_ADD, server->listen_fd, &ev);
#elif defined(__APPLE__) || defined(__FreeBSD__)
        worker->event_fd = kqueue();
        
        /* Add listen socket to kqueue */
        struct kevent ev;
        EV_SET(&ev, server->listen_fd, EVFILT_READ, EV_ADD, 0, 0, NULL);
        kevent(worker->event_fd, &ev, 1, NULL, 0, NULL);
#endif
        
        /* Start thread */
        void** args = malloc(2 * sizeof(void*));
        args[0] = worker;
        args[1] = server;
        pthread_create(&worker->thread, NULL, worker_thread, args);
    }
    
    return 0;
}
 
void server_shutdown(Server* server) {
    server->shutdown = 1;
    
    /* Wait for workers */
    for (int i = 0; i < server->num_workers; i++) {
        pthread_join(server->workers[i].thread, NULL);
    }
}
 
void server_destroy(Server* server) {
    if (server->listen_fd >= 0) {
        close(server->listen_fd);
    }
    
    /* Cleanup connection pool */
    Connection* conn = server->conn_pool.free_list;
    while (conn) {
        Connection* next = conn->next;
        arena_destroy(conn->arena);
        free(conn);
        conn = next;
    }
    
    pthread_mutex_destroy(&server->conn_pool.lock);
    free(server);
}
 
/* ===== Request Processing ===== */
 
int parse_request_incremental(Connection* conn) {
    size_t bytes_consumed;
    HTTPParseResult result = http_parse_request(
        conn->recv_buffer,
        conn->recv_len,
        &conn->request,
        &bytes_consumed
    );
    
    if (result == HTTP_PARSE_OK) {
        conn->request_complete = 1;
        conn->recv_pos = bytes_consumed;
        return 1;
    } else if (result == HTTP_PARSE_INCOMPLETE) {
        return 0;
    } else {
        return -1;
    }
}
 
int send_error_response(Connection* conn, int status_code) {
    const char* status_text = "Error";
    
    switch (status_code) {
        case 400: status_text = "Bad Request"; break;
        case 404: status_text = "Not Found"; break;
        case 500: status_text = "Internal Server Error"; break;
        case 503: status_text = "Service Unavailable"; break;
    }
    
    char response[1024];
    int len = snprintf(response, sizeof(response),
        "HTTP/1.1 %d %s\r\n"
        "Content-Length: 0\r\n"
        "Connection: close\r\n"
        "\r\n",
        status_code, status_text
    );
    
    return send(conn->fd, response, len, 0);
}
 
int send_response(Connection* conn, const uint8_t* data, size_t len) {
    if (len > sizeof(conn->send_buffer)) {
        /* Too large - send directly (may need partial send handling) */
        ssize_t total_sent = 0;
        while (total_sent < len) {
            ssize_t sent = send(conn->fd, data + total_sent, len - total_sent, 0);
            if (sent <= 0) {
                if (sent < 0 && errno == EAGAIN) {
                    /* Would block - store state for later */
                    conn->send_buffer_ptr = data;
                    conn->send_len = len;
                    conn->send_pos = total_sent;
                    return 0;
                }
                return -1;
            }
            total_sent += sent;
        }
        return 1;
    }
    
    memcpy(conn->send_buffer, data, len);
    conn->send_len = len;
    conn->send_pos = 0;
    
    /* Try to send immediately */
    ssize_t sent = send(conn->fd, conn->send_buffer, len, 0);
    if (sent > 0) {
        conn->send_pos = sent;
        
        if (conn->send_pos >= conn->send_len) {
            return 1; /* Complete */
        }
    }
    
    return 0; /* Need to continue */
}
 
int handle_connection(Connection* conn, Server* server) {
    /* Call Python wrapper */
    return handle_connection_wrapper(conn, server);
}
 
/* ===== Event Loop (Linux epoll) ===== */
 
#ifdef __linux__
 
int event_loop_epoll(Worker* worker, Server* server) {
    struct epoll_event events[MAX_EVENTS];
    
    while (!server->shutdown) {
        int nfds = epoll_wait(worker->event_fd, events, MAX_EVENTS, 1000);
        
        for (int i = 0; i < nfds; i++) {
            if (events[i].data.ptr == NULL) {
                /* Listen socket - accept new connections */
                while (1) {
                    struct sockaddr_in client_addr;
                    socklen_t client_len = sizeof(client_addr);
                    
                    int client_fd = accept(server->listen_fd, 
                                         (struct sockaddr*)&client_addr, 
                                         &client_len);
                    
                    if (client_fd < 0) {
                        if (errno != EAGAIN && errno != EWOULDBLOCK) {
                            /* Error */
                        }
                        break;
                    }
                    
                    /* Configure socket */
                    set_nonblocking(client_fd);
                    if (server->config.tcp_nodelay) {
                        set_tcp_nodelay(client_fd, 1);
                    }
                    
                    /* Get connection from pool */
                    Connection* conn = connection_pool_acquire(&server->conn_pool);
                    conn->fd = client_fd;
                    conn->created_at = get_monotonic_time_ms();
                    
                    atomic_fetch_add_u64(&server->total_connections, 1, ATOMIC_RELAXED);
                    atomic_fetch_add_u64(&server->active_connections, 1, ATOMIC_RELAXED);
                    
                    /* Add to epoll */
                    struct epoll_event ev;
                    ev.events = EPOLLIN | EPOLLET;
                    ev.data.ptr = conn;
                    epoll_ctl(worker->event_fd, EPOLL_CTL_ADD, client_fd, &ev);
                }
            } else {
                /* Client socket event */
                Connection* conn = (Connection*)events[i].data.ptr;
                
                if (events[i].events & (EPOLLERR | EPOLLHUP)) {
                    /* Error or hangup */
                    epoll_ctl(worker->event_fd, EPOLL_CTL_DEL, conn->fd, NULL);
                    close(conn->fd);
                    atomic_fetch_add_u64(&server->active_connections, -1, ATOMIC_RELAXED);
                    connection_pool_release(&server->conn_pool, conn);
                    continue;
                }
                
                if (events[i].events & EPOLLIN) {
                    /* Read data */
                    ssize_t n = recv(conn->fd, 
                                   conn->recv_buffer + conn->recv_len,
                                   sizeof(conn->recv_buffer) - conn->recv_len,
                                   0);
                    
                    if (n <= 0) {
                        /* Connection closed */
                        epoll_ctl(worker->event_fd, EPOLL_CTL_DEL, conn->fd, NULL);
                        close(conn->fd);
                        atomic_fetch_add_u64(&server->active_connections, -1, ATOMIC_RELAXED);
                        connection_pool_release(&server->conn_pool, conn);
                        continue;
                    }
                    
                    conn->recv_len += n;
                    conn->last_activity = get_monotonic_time_ms();
                    
                    atomic_fetch_add_u64(&worker->bytes_received, n, ATOMIC_RELAXED);
                    
                    /* Try to parse request */
                    if (!conn->request_complete) {
                        int parse_result = parse_request_incremental(conn);
                        
                        if (parse_result < 0) {
                            /* Parse error */
                            send_error_response(conn, 400);
                            epoll_ctl(worker->event_fd, EPOLL_CTL_DEL, conn->fd, NULL);
                            close(conn->fd);
                            atomic_fetch_add_u64(&server->active_connections, -1, ATOMIC_RELAXED);
                            connection_pool_release(&server->conn_pool, conn);
                            continue;
                        } else if (parse_result > 0) {
                            /* Request complete - process it */
                            handle_connection(conn, server);
                            
                            atomic_fetch_add_u64(&worker->requests_handled, 1, ATOMIC_RELAXED);
                            atomic_fetch_add_u64(&server->total_requests, 1, ATOMIC_RELAXED);
                        }
                    }
                }
                
                if (events[i].events & EPOLLOUT) {
                    /* Can write */
                    if (conn->send_pos < conn->send_len) {
                        ssize_t sent = send(conn->fd,
                                          conn->send_buffer + conn->send_pos,
                                          conn->send_len - conn->send_pos,
                                          0);
                        
                        if (sent > 0) {
                            conn->send_pos += sent;
                            atomic_fetch_add_u64(&worker->bytes_sent, sent, ATOMIC_RELAXED);
                        }
                        
                        if (conn->send_pos >= conn->send_len) {
                            /* Response sent - close or keep-alive */
                            if (!conn->keep_alive) {
                                epoll_ctl(worker->event_fd, EPOLL_CTL_DEL, conn->fd, NULL);
                                close(conn->fd);
                                atomic_fetch_add_u64(&server->active_connections, -1, ATOMIC_RELAXED);
                                connection_pool_release(&server->conn_pool, conn);
                            } else {
                                /* Keep-alive - reset for next request */
                                connection_reset(conn);
                            }
                        }
                    }
                }
            }
        }
    }
    
    return 0;
}
 
#endif /* __linux__ */
 
/* Fallback select-based event loop */
#if !defined(__linux__) && !defined(__APPLE__) && !defined(__FreeBSD__)
 
int event_loop_select(Worker* worker, Server* server) {
    /* Simple select-based implementation - fallback */
    return 0;
}
 
#endif
 
