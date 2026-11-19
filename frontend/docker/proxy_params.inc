# Shared proxy settings for the /api locations.
# Note: proxy_set_header in a location replaces inherited ones, so the
# X-API-Key line in each location must sit alongside these includes.
proxy_http_version 1.1;
proxy_set_header Host $host;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_connect_timeout 5s;
proxy_read_timeout 30s;
proxy_send_timeout 30s;
