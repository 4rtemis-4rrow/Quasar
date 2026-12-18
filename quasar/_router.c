#include "_router.h"
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
 
static inline uint8_t hash_char(char ch) {
    /* Simple hash for O(1) child lookup */
    return (uint8_t)ch;
}
 
static DFANode* node_create(void) {
    DFANode* node = (DFANode*)calloc(1, sizeof(DFANode));
    node->route_id = -1;
    node->param_child = NULL;
    memset(node->children, 0, sizeof(node->children));
    return node;
}
 
static void node_destroy(DFANode* node) {
    if (!node) return;
    
    /* Destroy all children */
    for (int i = 0; i < CHILD_HASH_SIZE; i++) {
        if (node->children[i]) {
            node_destroy(node->children[i]);
        }
    }
    
    /* Destroy param child */
    if (node->param_child) {
        node_destroy(node->param_child);
    }
    
    free(node);
}
 
Router* router_create(void) {
    Router* router = (Router*)malloc(sizeof(Router));
    if (!router) return NULL;
    
    router->root = node_create();
    router->route_count = 0;
    router->total_nodes = 1;
    
    return router;
}
 
static ParamType parse_param_type(const char* type_str) {
    if (!type_str || strcmp(type_str, "str") == 0) return PARAM_TYPE_STR;
    if (strcmp(type_str, "int") == 0) return PARAM_TYPE_INT;
    if (strcmp(type_str, "float") == 0) return PARAM_TYPE_FLOAT;
    if (strcmp(type_str, "path") == 0) return PARAM_TYPE_PATH;
    if (strcmp(type_str, "uuid") == 0) return PARAM_TYPE_UUID;
    return PARAM_TYPE_STR;
}
 
static int validate_param_value(const char* value, size_t len, ParamType type) {
    switch (type) {
        case PARAM_TYPE_INT:
            for (size_t i = 0; i < len; i++) {
                if (!isdigit(value[i]) && !(i == 0 && value[i] == '-')) {
                    return 0;
                }
            }
            return len > 0;
            
        case PARAM_TYPE_FLOAT:
            /* Simple float validation */
            int has_dot = 0;
            for (size_t i = 0; i < len; i++) {
                if (value[i] == '.') {
                    if (has_dot) return 0;
                    has_dot = 1;
                } else if (!isdigit(value[i]) && !(i == 0 && value[i] == '-')) {
                    return 0;
                }
            }
            return len > 0;
            
        case PARAM_TYPE_UUID:
            /* UUID format: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx */
            if (len != 36) return 0;
            for (size_t i = 0; i < len; i++) {
                if (i == 8 || i == 13 || i == 18 || i == 23) {
                    if (value[i] != '-') return 0;
                } else {
                    if (!isxdigit(value[i])) return 0;
                }
            }
            return 1;
            
        case PARAM_TYPE_PATH:
        case PARAM_TYPE_STR:
        default:
            return 1;
    }
}
 
int router_add_route(Router* router, const char* pattern, int route_id) {
    if (!router || !pattern) return -1;
    
    DFANode* current = router->root;
    const char* p = pattern;
    
    while (*p) {
        if (*p == '{') {
            /* Parse parameter */
            p++;
            const char* name_start = p;
            while (*p && *p != ':' && *p != '}') p++;
            
            size_t name_len = p - name_start;
            if (name_len >= MAX_PARAM_NAME_LEN) return -1;
            
            char param_name[MAX_PARAM_NAME_LEN];
            memcpy(param_name, name_start, name_len);
            param_name[name_len] = '\0';
            
            ParamType param_type = PARAM_TYPE_STR;
            if (*p == ':') {
                p++;
                const char* type_start = p;
                while (*p && *p != '}') p++;
                
                size_t type_len = p - type_start;
                char type_str[32];
                if (type_len < 32) {
                    memcpy(type_str, type_start, type_len);
                    type_str[type_len] = '\0';
                    param_type = parse_param_type(type_str);
                }
            }
            
            if (*p == '}') p++;
            
            /* Create or get param node */
            if (!current->param_child) {
                current->param_child = node_create();
                current->param_child->is_param = 1;
                current->param_child->param_type = param_type;
                strncpy(current->param_child->param_name, param_name, MAX_PARAM_NAME_LEN - 1);
                router->total_nodes++;
            }
            
            current = current->param_child;
        } else {
            /* Regular character - use hash table */
            char ch = *p;
            uint8_t hash = hash_char(ch);
            
            if (!current->children[hash]) {
                current->children[hash] = node_create();
                current->children[hash]->ch = ch;
                current->children[hash]->is_param = 0;
                router->total_nodes++;
            }
            
            current = current->children[hash];
            p++;
        }
    }
    
    current->route_id = route_id;
    router->route_count++;
    
    return 0;
}
 
static int match_param(const char* path, size_t* pos, size_t path_len, ParamType type,
                       const char** value_start, size_t* value_len) {
    const char* start = path + *pos;
    const char* p = start;
    
    if (type == PARAM_TYPE_PATH) {
        /* Match everything remaining */
        *value_start = start;
        *value_len = path_len - *pos;
        *pos = path_len;
        return 1;
    }
    
    /* Match until next '/' or end */
    while (*pos < path_len && path[*pos] != '/') {
        (*pos)++;
    }
    
    *value_start = start;
    *value_len = path + *pos - start;
    
    /* Validate parameter value */
    return *value_len > 0 && validate_param_value(*value_start, *value_len, type);
}
 
int router_match(Router* router, const char* path, size_t path_len, RouteMatch* match) {
    if (!router || !path || !match) return 0;
    
    match->route_id = -1;
    match->param_count = 0;
    
    DFANode* current = router->root;
    size_t pos = 0;
    
    while (pos < path_len) {
        char ch = path[pos];
        
        /* Try exact match first (hash table O(1) lookup) */
        uint8_t hash = hash_char(ch);
        DFANode* child = current->children[hash];
        
        if (child && child->ch == ch) {
            current = child;
            current->access_count++;  /* Track for optimization */
            pos++;
            continue;
        }
        
        /* Try parameter match */
        if (current->param_child) {
            const char* value_start;
            size_t value_len;
            size_t old_pos = pos;
            
            if (match_param(path, &pos, path_len, current->param_child->param_type,
                           &value_start, &value_len)) {
                if (match->param_count < MAX_PARAMS) {
                    RouteParam* param = &match->params[match->param_count++];
                    strncpy(param->name, current->param_child->param_name, MAX_PARAM_NAME_LEN - 1);
                    param->type = current->param_child->param_type;
                    param->value = value_start;
                    param->value_len = value_len;
                }
                
                current = current->param_child;
                current->access_count++;
                continue;
            } else {
                pos = old_pos;
            }
        }
        
        /* No match found */
        return 0;
    }
    
    if (current->route_id >= 0) {
        match->route_id = current->route_id;
        return 1;
    }
    
    return 0;
}
 
void router_compile(Router* router) {
    /* Future: Could reorder nodes based on access_count for better cache locality */
    /* Future: Could compress paths with single children */
    (void)router;
}
 
void router_destroy(Router* router) {
    if (!router) return;
    
    node_destroy(router->root);
    free(router);
}
 
static int get_max_depth(DFANode* node, int current_depth) {
    if (!node) return current_depth;
    
    int max = current_depth;
    
    for (int i = 0; i < CHILD_HASH_SIZE; i++) {
        if (node->children[i]) {
            int child_depth = get_max_depth(node->children[i], current_depth + 1);
            if (child_depth > max) max = child_depth;
        }
    }
    
    if (node->param_child) {
        int param_depth = get_max_depth(node->param_child, current_depth + 1);
        if (param_depth > max) max = param_depth;
    }
    
    return max;
}
 
RouterStats router_stats(Router* router) {
    RouterStats stats;
    stats.total_routes = router->route_count;
    stats.total_nodes = router->total_nodes;
    stats.max_depth = get_max_depth(router->root, 0);
    stats.memory_usage = router->total_nodes * sizeof(DFANode);
    return stats;
}
 
