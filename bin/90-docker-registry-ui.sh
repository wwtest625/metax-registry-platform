#!/bin/sh

# 原有变量替换
sed -i "s~\${DOCKER_REGISTRY_UI_TITLE}~${DOCKER_REGISTRY_UI_TITLE}~" /usr/share/nginx/html/index.html
sed -i "s~\${REGISTRY_URL}~${REGISTRY_URL}~" /usr/share/nginx/html/index.html
sed -i "s~\${REGISTRY_TITLE}~${REGISTRY_TITLE}~" /usr/share/nginx/html/index.html
sed -i "s~\${PULL_URL}~${PULL_URL}~" /usr/share/nginx/html/index.html
sed -i "s~\${SINGLE_REGISTRY}~${SINGLE_REGISTRY}~" /usr/share/nginx/html/index.html
sed -i "s~\${CATALOG_ELEMENTS_LIMIT}~${CATALOG_ELEMENTS_LIMIT}~" /usr/share/nginx/html/index.html
sed -i "s~\${SHOW_CONTENT_DIGEST}~${SHOW_CONTENT_DIGEST}~" /usr/share/nginx/html/index.html
sed -i "s~\${SHOW_TAG_HISTORY}~${SHOW_TAG_HISTORY}~" /usr/share/nginx/html/index.html
sed -i "s~\${DEFAULT_REGISTRIES}~${DEFAULT_REGISTRIES}~" /usr/share/nginx/html/index.html
sed -i "s~\${READ_ONLY_REGISTRIES}~${READ_ONLY_REGISTRIES}~" /usr/share/nginx/html/index.html
sed -i "s~\${SHOW_CATALOG_NB_TAGS}~${SHOW_CATALOG_NB_TAGS}~" /usr/share/nginx/html/index.html
sed -i "s~\${HISTORY_CUSTOM_LABELS}~${HISTORY_CUSTOM_LABELS}~" /usr/share/nginx/html/index.html
sed -i "s~\${USE_CONTROL_CACHE_HEADER}~${USE_CONTROL_CACHE_HEADER}~" /usr/share/nginx/html/index.html
sed -i "s~\${TAGLIST_ORDER}~${TAGLIST_ORDER}~" /usr/share/nginx/html/index.html
sed -i "s~\${CATALOG_DEFAULT_EXPANDED}~${CATALOG_DEFAULT_EXPANDED}~" /usr/share/nginx/html/index.html
sed -i "s~\${CATALOG_MIN_BRANCHES}~${CATALOG_MIN_BRANCHES}~" /usr/share/nginx/html/index.html
sed -i "s~\${CATALOG_MAX_BRANCHES}~${CATALOG_MAX_BRANCHES}~" /usr/share/nginx/html/index.html
sed -i "s~\${TAGLIST_PAGE_SIZE}~${TAGLIST_PAGE_SIZE}~" /usr/share/nginx/html/index.html
sed -i "s~\${REGISTRY_SECURED}~${REGISTRY_SECURED}~" /usr/share/nginx/html/index.html
sed -i "s~\${ENABLE_VERSION_NOTIFICATION}~${ENABLE_VERSION_NOTIFICATION}~" /usr/share/nginx/html/index.html

# 自定义：替换 ARCHIVE_API_URL
sed -i "s~\${ARCHIVE_API_URL}~${ARCHIVE_API_URL}~" /usr/share/nginx/html/index.html

# DELETE_IMAGES
if [ -z "${DELETE_IMAGES}" ] || [ "${DELETE_IMAGES}" = false ] ; then
  sed -i "s/\${DELETE_IMAGES}/false/" /usr/share/nginx/html/index.html
else
  sed -i "s/\${DELETE_IMAGES}/true/" /usr/share/nginx/html/index.html
fi

# nginx 代理配置
if [ -n "${NGINX_PROXY_PASS_URL}" ] ; then
  sed -i "s,\${NGINX_PROXY_PASS_URL},${NGINX_PROXY_PASS_URL}," /etc/nginx/conf.d/default.conf
  sed -i "s/#r / /" /etc/nginx/conf.d/default.conf
fi
