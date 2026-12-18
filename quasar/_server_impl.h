#ifndef SATANIC_SERVER_H
#define SATANIC_SERVER_H

#include <stdint.h>
#include <stddef.h>
#include <pthread.h>
#include "_atomic.h"
#include "_http.h"
#include "_arena.h"

#define MAX_EVENTS 1024
#define MAX_WORKERS 128
#define CONNECTION_BUFFER_SIZE 65536
#define RESPONSE_BUFFER_SIZE 262144

/* Connection states */
typedef enum {
    CONN_STATE_READING_HEADERS,
    CONN_STATE_READING_BODY,
    CONN_STATE_PROCESSING,
    CONN_STATE_WRITING_RESPONSE,
    CONN_STATE_KEEPALIVE,
    CONN_STATE_CLOSING
} ConnectionState;

/* Connection object */
typedef struct Connection {
    int fd;
    ConnectionState state;
    
    /* Buffers */
    uint8_t recv_buffer[CONNECTION_BUFFER_SIZE];
    size_t recv_len;
    size_t recv_pos;
    
    uint8_t send_buffer[RESPONSE_BUFFER_SIZE];
    const uint8_t* send_buffer_ptr;
    size_t send_len;
    size_t send_pos;
    
    /* Parsed request */
    HTTPRequest request;
    int request_complete;
    
    /* Timing */
    uint64_t last_activity;
    uint64_t created_at;
    
    /* Arena for request-scoped allocations */
    Arena* arena;
    
    /* Keep-alive */
    int keep_alive;
    int requests_served;
    
    /* Next in pool */
    struct Connection* next;
} Connection;

/* Connection pool */
typedef struct {
    Connection* free_list;
    atomic_uint32 active_count;
    atomic_uint32 total_created;
    pthread_mutex_t lock;
} ConnectionPool;

/* Worker thread */
typedef struct {
    pthread_t thread;
    int worker_id;
    int running;
    
    /* epoll/kqueue fd */
    int event_fd;
    
    /* Statistics */
    atomic_uint64 requests_handled;
    atomic_uint64 bytes_received;
    atomic_uint64 bytes_sent;
    atomic_uint64 errors;
} Worker;

/* Server configuration */
typedef struct {
    char host[256];
    uint16_t port;
    int workers;
    int backlog;
    
    /* Socket options */
    int tcp_nodelay;
    int tcp_fastopen;
    int tcp_defer_accept;
    int so_reuseport;
    
    /* Timeouts (milliseconds) */
    int connection_timeout;
    int keepalive_timeout;
    int header_timeout;
    
    /* Limits */
    int max_connections;
    int max_header_size;
    int max_body_size;
    
    /* Performance */
    int enable_pipelining;
    int enable_sendfile;
    int preallocate_connections;
} ServerConfig;

/* Server state */
typedef struct {
    ServerConfig config;
    
    /* Listen socket */
    int listen_fd;
    
    /* Workers */
    Worker workers[MAX_WORKERS];
    int num_workers;
    
    /* Connection pool */
    ConnectionPool conn_pool;
    
    /* Statistics */
    atomic_uint64 total_requests;
    atomic_uint64 total_connections;
    atomic_uint64 active_connections;
    
    /* Shutdown flag */
    volatile int shutdown;
    
    /* Python callback */
    void* py_app;
} Server;

/* Server lifecycle */
Server* server_create(ServerConfig* config);
int server_bind_and_listen(Server* server);
int server_start_workers(Server* server);
void server_shutdown(Server* server);
void server_destroy(Server* server);

/* Connection management */
Connection* connection_pool_acquire(ConnectionPool* pool);
void connection_pool_release(ConnectionPool* pool, Connection* conn);
void connection_reset(Connection* conn);

/* Event loop (platform-specific) */
#ifdef __linux__
int event_loop_epoll(Worker* worker, Server* server);
#elif defined(__APPLE__) || defined(__FreeBSD__)
int event_loop_kqueue(Worker* worker, Server* server);
#else
int event_loop_select(Worker* worker, Server* server);
#endif

/* Request processing */
int handle_connection(Connection* conn, Server* server);
int parse_request_incremental(Connection* conn);
int send_response(Connection* conn, const uint8_t* data, size_t len);
int send_error_response(Connection* conn, int status_code);

/* Utility */
uint64_t get_monotonic_time_ms(void);
void set_nonblocking(int fd);
void set_tcp_nodelay(int fd, int enable);
void set_tcp_fastopen(int fd, int queue_size);

#endif /* SATANIC_SERVER_H */
