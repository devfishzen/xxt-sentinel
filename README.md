# XXT Sentinel

一个只读、自托管的学习通（超星）未完成作业监控面板。

它按设定的间隔读取课程、作业列表和截止时间，在剩余时间进入阈值时通过 QQ 邮箱提醒；不签到、不答题、不提交、不下载。账号和邮件配置都保存在你自己的服务器上。

## 功能

- Docker 单容器部署，数据保存在本地 SQLite
- 网页管理面板：多账号、独立设置、账号切换
- 每个账号独立：扫描间隔、课程范围、收件邮箱、提醒阈值、免打扰时段
- 登录支持手机号密码或浏览器 Cookie；Cookie / 密码使用服务端密钥加密
- 提醒时间完全自定义（5 分钟到 30 天，最多 8 个，可全部删除）
- 已完成 / 待批阅 / 已交 / 已作答等作业不会进入提醒
- 只读查询：没有签到、答题、提交、下载接口
- 保守请求策略：最低 30 分钟、串行扫描、随机抖动、429 等待、9010 冷静期
- 登录后记住设备；新设备仍需管理员密码

## 快速部署

需要 Linux 服务器、Docker 24+、Docker Compose v2。

```bash
cp .env.example .env
```

生成管理密码和 Fernet 密钥：

```bash
# 管理密码：至少 12 位
openssl rand -base64 24

# 加密密钥
python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

编辑 `.env`：

```dotenv
XXT_ADMIN_PASSWORD=替换成随机管理密码
XXT_SECRET_KEY=替换成上面生成的Fernet key
XXT_ALLOWED_HOSTS=你的域名
XXT_COOKIE_SECURE=true
XXT_BIND_IP=127.0.0.1
```

启动：

```bash
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:8080/healthz
```

默认只监听 `127.0.0.1:8080`，建议用 Caddy 或 Nginx 提供 HTTPS。`deploy/` 目录有示例配置。

如果希望局域网直接访问，把 `XXT_BIND_IP` 改成服务器局域网 IP，并把 `XXT_ALLOWED_HOSTS` 改成实际访问地址；不要直接暴露到公网。

## 反向代理

Caddy 示例：

```caddyfile
sentinel.example.com {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8080
}
```

Nginx 示例见 `deploy/nginx.conf`。HTTPS 场景下设置：

```dotenv
XXT_ALLOWED_HOSTS=sentinel.example.com
XXT_COOKIE_SECURE=true
```

## 首次使用

1. 打开站点根地址，输入管理密码；
2. 点“添加账号”；
3. 用手机号密码登录，或从已登录学习通的浏览器复制 Cookie（验证码账号推荐 Cookie）；
4. 连接后默认勾选前 8 门课程，可在“账号管理 → 课程范围”调整；
5. 在“系统设置”配置 QQ 邮箱 SMTP；
6. 在账号设置中填收件邮箱、提醒阈值、免打扰时间；
7. 点“立即扫描”。

登录页面就是站点根路径，不依赖前端路由；登录成功后会记住当前设备，新设备仍需密码。

## QQ 邮箱 SMTP

1. QQ 邮箱 → 设置 → 账号与安全 → 开启 SMTP 服务；
2. 生成授权码（不是 QQ 登录密码）；
3. 面板填写：
   - 服务器 `smtp.qq.com`
   - 端口 `465`
   - 发件邮箱
   - 授权码
   - 勾选 SSL
4. 保存后发送测试邮件。

## 安全

- Cookie、学习通密码、SMTP 授权码使用 Fernet 加密
- 管理密码只从环境变量读取，不写入数据库
- 登录失败限流、CSRF、CSP、安全响应头
- 容器非 root、只读根文件系统、`cap_drop: ALL`
- 只允许访问学习通域名和配置的 SMTP 服务

没有任何工具能保证学习通“绝不风控”。本项目不绕过验证码；遇到验证码请用浏览器登录后导入 Cookie，遇到风控冷静期至少停 6 小时。

## 测试

```bash
pip install -r requirements-dev.txt
pytest -q
```

## 许可

MIT。学习通协议与解析逻辑参考并裁剪自 [DanMo661/xuexitong-cli](https://github.com/DanMo661/xuexitong-cli)，原始 MIT 许可见 `THIRD_PARTY_NOTICES.md`。

本项目与学习通/超星官方无关。
