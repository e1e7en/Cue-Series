# Cue-Series

在群晖或其他 Docker 设备上订阅电视剧，让 Cue 按季、按集检查新资源并提交到 115 网盘。此项目基于 [Mukicheung/Cue v2.1.0](https://github.com/Mukicheung/Cue/tree/f20856dcb2d050d50b041ed569a000adc5fd8cb6) 修改，由社区独立维护。

## 群晖直接拉取镜像

下载 [docker-compose.yml](https://raw.githubusercontent.com/e1e7en/Cue-Series/main/deploy/synology/docker-compose.yml)，或复制[配置内容](deploy/synology/docker-compose.yml)。在 Container Manager → 项目 → 新增中选择项目目录，上传配置或粘贴到编辑器，完成后启动。无需下载源码。镜像 `ghcr.io/e1e7en/cue-series:latest` 支持 Linux amd64 和 arm64。

打开 `http://群晖IP:8766`，进入设置，扫码绑定 115 并选好目录。在「列表 / 任务 → 自动追剧」中填写剧名、季号、起追集数，可选填年份和本季总集数。已有前 10 集就从第 11 集开始。

已有部署请先参考[数据保留与更新说明](SERIES.md)，沿用原项目和数据卷。镜像构建进度可在 [GitHub Actions](https://github.com/e1e7en/Cue-Series/actions/workflows/publish-image.yml) 查看。

## 从源码构建

下载仓库源码并解压。在群晖 Container Manager 中新增项目，选择直接包含 `Dockerfile` 和 `docker-compose.yml` 的目录，使用已有的 YAML 文件构建并启动。也可以在该目录运行以下命令。

```sh
docker compose up -d --build
docker compose ps
```

首次本地构建需要访问 Docker Hub 和 PyPI。部署、升级和故障排查见 [群晖使用说明](SERIES.md)。上游的镜像、安装脚本和桌面安装包不含追剧改动。

## 追剧规则

**豆瓣想看联动** 在「设置 → 豆瓣」勾选自动监测及「新增想看的电视剧自动追剧」，点击「保存并同步」。默认关闭，需要使用扫码绑定的 115 模式。首次绑定仅记录历史片单。后续同步新增想看时，程序读取对应豆瓣公开详情页，电影沿用原流程，剧集按季从第 1 集开始追。已有同名同季订阅保留原进度和暂停状态。关闭联动或解绑豆瓣不会取消已创建的追剧。

没有季号时默认第一季，能读取总集数时会自动填入。识别失败约 30 分钟后重试。若已收藏部分集数，可先在「自动追剧」里手动设置起追集数。豆瓣片单需要公开可读。

- 每季约 30 分钟检查一次，每轮最多添加 5 集。支持立即检查、暂停、恢复和移除订阅。
- 识别 `S02E11`、`第二季 第十一集` 等单集标记。无季号的 `EP11` 默认归第一季。跳过能识别出的合集、预告和多集范围。
- 按集去重，允许后续补漏。设置总集数后，从起追集到最后一集都完成验证才停止检查。
- 实际结果取决于片源收录和命名。程序不扫描网盘中手工添加的旧集。失败或待核对的任务需在「115 入库」中处理。

## 隐私与测试

仅在可信局域网使用，避免将服务直接暴露到公网。请妥善保管数据卷，勿将 Cookie、令牌、数据库、密钥或个人日志上传到 GitHub。详见 [安全说明](SECURITY.md)。

开发时可用 Python 3.11 或更新版本安装 `pip install -e ".[dev]"`，然后运行 `python -m pytest -q`。追剧测试使用模拟 115 接口，未在真实 115 账号或群晖硬件上验证。请仅管理你有权获取的内容。

## 来源与许可

保留原作者 Mukicheung 及上游贡献者的署名和 [Apache License 2.0](LICENSE)。本版修改了任务调度、数据库、API、前端和部署配置，新增单集识别与追剧测试。未沿用上游自动发布镜像的工作流。
