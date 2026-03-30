FROM php:8.3-apache-bookworm

RUN apt-get update && apt-get install -y \
    cron \
    libpng-dev \
    libjpeg62-turbo-dev \
    libfreetype6-dev \
    libzip-dev \
    libicu-dev \
    libldap2-dev \
    libcurl4-openssl-dev \
    libc-client-dev \
    libkrb5-dev \
    libxml2-dev \
    libexif-dev \
    unzip \
    && docker-php-ext-configure gd --with-freetype --with-jpeg \
    && docker-php-ext-configure imap --with-kerberos --with-imap-ssl \
    && docker-php-ext-install -j$(nproc) \
        gd \
        mysqli \
        pdo_mysql \
        zip \
        intl \
        ldap \
        curl \
        imap \
        bcmath \
        exif \
        xml \
    && a2enmod rewrite \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# PHP configuration
RUN cp "$PHP_INI_DIR/php.ini-development" "$PHP_INI_DIR/php.ini"
COPY php.ini /usr/local/etc/php/conf.d/espocrm.ini

# Enable AllowOverride for .htaccess support
RUN sed -ri -e 's/AllowOverride None/AllowOverride All/g' /etc/apache2/apache2.conf \
    && a2enmod headers

# Download and extract EspoCRM release
RUN curl -fsSL https://www.espocrm.com/downloads/EspoCRM-9.3.4.zip -o /tmp/espocrm.zip \
    && unzip /tmp/espocrm.zip -d /tmp/espocrm \
    && cp -a /tmp/espocrm/EspoCRM-9.3.4/. /var/www/html/ \
    && rm -rf /tmp/espocrm /tmp/espocrm.zip \
    && chown -R www-data:www-data /var/www/html

WORKDIR /var/www/html

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

EXPOSE 80

ENTRYPOINT ["entrypoint.sh"]
CMD ["apache2-foreground"]
