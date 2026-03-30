#!/bin/bash
set -e

# Fix permissions
chown -R www-data:www-data /var/www/html

# Set up EspoCRM cron job for scheduled tasks (emails, notifications, reminders)
echo "* * * * * cd /var/www/html; /usr/local/bin/php -f cron.php > /dev/null 2>&1" | crontab -u www-data -
cron

exec "$@"
