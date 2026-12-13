FROM node:24-alpine AS storefront
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:1.30-alpine

ENV GATEWAY_LISTEN=80 \
    GATEWAY_CONFIG_DIR=/etc/nginx/gateway \
    DNS_RESOLVER=127.0.0.11 \
    AUTH_UPSTREAM=auth-service:8000 \
    PRODUCT_UPSTREAM=product-service:8000 \
    CART_UPSTREAM=cart-service:8000 \
    ORDER_UPSTREAM=order-service:8000 \
    PAYMENT_UPSTREAM=payment-service:8000 \
    PAYMENT_IPN_UPSTREAM=payment-ipn:8000 \
    REVIEW_UPSTREAM=review-service:8000 \
    TRUSTED_PROXY_CIDR=192.0.2.254/32 \
    AUTH_RATE_LIMIT=10r/m \
    UPSTREAM_READ_TIMEOUT=15s \
    FRONTEND_ROOT=/usr/share/nginx/html

# Only substitute our settings; preserve nginx variables such as $uri/$request_id.
ENV NGINX_ENVSUBST_FILTER="^(GATEWAY_LISTEN|GATEWAY_CONFIG_DIR|DNS_RESOLVER|AUTH_UPSTREAM|PRODUCT_UPSTREAM|CART_UPSTREAM|ORDER_UPSTREAM|PAYMENT_UPSTREAM|PAYMENT_IPN_UPSTREAM|REVIEW_UPSTREAM|AUTH_RATE_LIMIT|UPSTREAM_READ_TIMEOUT|FRONTEND_ROOT|TRUSTED_PROXY_CIDR)$"

COPY gateway/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY gateway/proxy-common.conf /etc/nginx/gateway/proxy-common.conf
COPY --from=storefront /web/dist /usr/share/nginx/html

EXPOSE 80
