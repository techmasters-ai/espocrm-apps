#!/bin/bash
set -e

# Fix permissions
chown -R www-data:www-data /var/www/html

exec "$@"
