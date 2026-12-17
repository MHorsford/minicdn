proxy_cache wan_control;
proxy_cache_key "$uri$is_args$args";
proxy_cache_lock on;
proxy_ignore_headers Cache-Control Expires;
proxy_hide_header Cache-Control;
proxy_hide_header Access-Control-Allow-Origin;
