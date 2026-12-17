FROM nginx:1.27-alpine
ARG GIT_SHA=dev
ARG BUILD_TIME=unknown
COPY site/ /usr/share/nginx/html/
COPY nginx.conf /etc/nginx/conf.d/default.conf
# version.json lets the watchdog confirm which commit is actually live
RUN printf '{"sha":"%s","built_at":"%s"}\n' "$GIT_SHA" "$BUILD_TIME" > /usr/share/nginx/html/version.json
