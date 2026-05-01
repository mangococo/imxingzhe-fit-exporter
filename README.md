# imxingzhe-fit-exporter

2026 年，自动化批量导出行者运动记录为 FIT 文件的 Python 工具。

这个脚本会调用行者网页版接口分页获取运动记录，并逐条下载对应的 `.fit` 文件。导出的文件会使用运动记录标题命名，例如：

```text
2025-12-01 上午 骑行.fit
```

## 功能

- 分页获取全部行者运动记录
- 批量导出 FIT 文件
- 使用运动标题作为文件名
- 自动清理文件名中的非法字符
- 默认跳过已存在文件，方便中断后继续
- 支持从指定 `offset` 恢复
- 认证过期时引导用户从浏览器重新获取 `Authorization` / `Cookie`，并继续当前任务
- 仅使用 Python 标准库，无第三方依赖

## 环境要求

- Python 3.9+
- 一个可用的行者网页版登录态

## 快速开始

先从浏览器登录行者网页版：

```text
https://www.imxingzhe.com/workouts/list
```

打开浏览器开发者工具，进入 Network，刷新页面，找到：

```text
/api/v1/pgworkout/
```

复制请求头里的 `Authorization`，通常格式为：

```text
Authorization: Bearer xxxxxxxxxxxxx
```

然后运行：

```bash
IMXINGZHE_TOKEN='xxxxxxxxxxxxx' python3 export_xingzhe_fit.py
```

如果接口还需要 Cookie：

```bash
IMXINGZHE_TOKEN='xxxxxxxxxxxxx' \
IMXINGZHE_COOKIE='你的完整 Cookie 字符串' \
python3 export_xingzhe_fit.py
```

默认输出目录是当前目录下的 `xingzhe_fit/`。

## 常用参数

指定输出目录：

```bash
python3 export_xingzhe_fit.py --token 'xxxxxxxxxxxxx' --output-dir ./fit_files
```

从指定分页位置继续：

```bash
python3 export_xingzhe_fit.py --token 'xxxxxxxxxxxxx' --offset 144
```

测试前几页：

```bash
python3 export_xingzhe_fit.py --token 'xxxxxxxxxxxxx' --max-pages 2
```

覆盖已存在文件：

```bash
python3 export_xingzhe_fit.py --token 'xxxxxxxxxxxxx' --overwrite
```

认证过期时不自动打开浏览器：

```bash
python3 export_xingzhe_fit.py --token 'xxxxxxxxxxxxx' --no-open-browser
```

## 认证过期后怎么办

如果下载过程中认证失效，脚本会暂停并提示：

1. 打开 `https://www.imxingzhe.com/workouts/list`
2. 登录后打开开发者工具
3. 在 Network 里找到 `/api/v1/pgworkout/`
4. 复制新的 `Authorization`
5. 必要时复制新的 `Cookie`
6. 粘贴回终端

脚本会使用新的认证信息继续当前失败的请求。

如果脚本意外退出，也可以根据最后成功的分页继续。例如最后看到：

```text
Page 9: offset=128, records=16
```

这一页已经完成后，下一页可以从 `offset=144` 继续：

```bash
python3 export_xingzhe_fit.py --token 'xxxxxxxxxxxxx' --offset 144
```

脚本默认会跳过已存在文件，所以直接从头运行也可以。

## 安全说明

不要把 `Authorization`、Bearer token、Cookie 或下载下来的个人运动数据提交到公开仓库。

推荐使用环境变量传入认证信息：

```bash
IMXINGZHE_TOKEN='xxxxxxxxxxxxx' python3 export_xingzhe_fit.py
```

`.gitignore` 已默认忽略常见导出目录和本地环境文件。

## 免责声明

本项目仅用于导出个人在行者平台上的运动记录备份。请遵守行者网站的服务条款和接口访问限制，不要高频请求或用于未授权的数据获取。

## License

MIT
