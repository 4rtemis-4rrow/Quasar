#ifndef SATANIC_ROUTER_V2_H
#define SATANIC_ROUTER_V2_H

#include <stddef.h>
#include <stdint.h>

#define MAX_PARAMS 16
#define MAX_PARAM_NAME_LEN 64
#define CHILD_HASH_SIZE 256  /* Hash table for O(1) child lookup */

typedef enum {
    PARAM_TYPE_STR,
    PARAM_TYPE_INT,
    PARAM_TYPE_FLOAT,
    PARAM_TYPE_PATH,
    PARAM_TYPE_UUID
} ParamType;

typedef struct {
    char name[MAX_PARAM_NAME_LEN];
    ParamType type;
    const char* value;
    size_t value_len;
} RouteParam;

typedef struct {
    int route_id;
    RouteParam params[MAX_PARAMS];
    int param_count;
} RouteMatch;

/* DFA node with hash table for children */
typedef struct DFANode {
    /* Character-indexed children (hash table) */
    struct DFANode* children[CHILD_HASH_SIZE];
    
    /* Parameter child (if any) */
    struct DFANode* param_child;
    
    /* Node metadata */
    char ch;
    int is_param;
    ParamType param_type;
    char param_name[MAX_PARAM_NAME_LEN];
    int route_id;
    
    /* Statistics for optimization */
    uint32_t access_count;
} DFANode;

typedef struct {
    DFANode* root;
    int route_count;
    int total_nodes;
} Router;

/* Create new router */
Router* router_create(void);

/* Add route pattern to router */
int router_add_route(Router* router, const char* pattern, int route_id);

/* Match a path against the router - O(path_length) */
int router_match(Router* router, const char* path, size_t path_len, RouteMatch* match);

/* Compile router into optimized DFA */
void router_compile(Router* router);

/* Destroy router */
void router_destroy(Router* router);

/* Get router statistics */
typedef struct {
    int total_routes;
    int total_nodes;
    int max_depth;
    size_t memory_usage;
} RouterStats;

RouterStats router_stats(Router* router);

#endif /* SATANIC_ROUTER_V2_H */
