# Cue-Series

在群晖或其他 Docker 设备上订阅电视剧，让 Cue 按季、按集检查新资源并提交到 115 网盘。此项目基于 [Mukicheung/Cue v2.1.0](https://github.com/Mukicheung/Cue/tree/f20856dcb2d050d50b041ed569a000adc5fd8cb6) 修改，由社区独立维护。

## 近期电影和剧集

打开首页时，服务端读取豆瓣按时间排列的热门电影和剧集，各最多 12 部。列表缓存一小时，重新打开页面可获取更新。豆瓣不可用时沿用缓存或本地精选，设置环境变量 `CUE_NO_RECENT=1` 可关闭。浏览片单不会创建下载任务。点击海报查询实际片源，搜索结果支持「重新查源」和按年份、季号、集数降序排列。

自动追剧会在剧名之外向搜索网关补查下一集，豆瓣待匹配影片有年份时也会补查片名加年份。新片能否找到取决于上游收录，追剧只自动提交匹配规则的单集。

在设置的「新增自定义片源」可添加可信的 UTF-8 RSS 2.0 地址（不含查询参数，令牌另填，建议 HTTPS）。每次查询检查前 2000 条，最多 2 MB。标题需含片名及集号，如「星河.S01E11.1080p」。支持 link、guid 或 enclosure 中的直接磁力链接，不跟随网页链接。只添加 RSS 时仍会使用默认网关，如需仅搜索本地和自定义片源，请设置 `CUE_NO_DEFAULT_SOURCE=1`。请只使用有权访问的资源。

## 群晖直接拉取镜像

### 从原版 Cue 升级

先停止原项目，备份挂载到 `/data` 的整个数据卷或目录。在原项目中保留项目名、服务名、端口、环境变量和数据挂载，只替换服务的 `image` 行。如果有 `build: .`，删除该行。

```yaml
image: ghcr.io/e1e7en/cue-series:latest
```

例如，原配置使用 `cue-data:/data` 时，请保留它和文件末尾的卷声明。直接用下方新装配置覆盖可能会创建空卷。拉取新镜像并重新部署原项目后，检查 115 绑定和片单。详见[数据保留与更新说明](SERIES.md)。

### 全新部署

在群晖 Container Manager → 项目 → 新增中选择项目目录，将下面的完整配置粘贴到 YAML 编辑器，或上传 [docker-compose.yml](https://raw.githubusercontent.com/e1e7en/Cue-Series/main/deploy/synology/docker-compose.yml)，然后启动项目。镜像支持 Linux amd64 和 arm64，无需下载源码。

```yaml
# Modified for Cue-Series on Synology DSM.
version: "3.8"
services:
  cinebridge:
    image: ghcr.io/e1e7en/cue-series:latest
    init: true
    restart: unless-stopped
    ports:
      - "8766:8766"
    environment:
      TZ: Asia/Shanghai
    volumes:
      - cinebridge-data:/data
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    read_only: true
    tmpfs:
      - /tmp:size=32m,mode=1777
    logging:
      driver: json-file
      options:
        max-size: "20m"
        max-file: "3"
volumes:
  cinebridge-data: {}
```

打开 `http://群晖IP:8766`，进入设置，扫码绑定 115 并选好目录。在「列表 / 任务 → 自动追剧」中填写剧名、季号、起追集数，可选填年份和本季总集数。已有前 10 集就从第 11 集开始。

镜像构建进度可在 [GitHub Actions](https://github.com/e1e7en/Cue-Series/actions/workflows/publish-image.yml) 查看。

## 从源码构建

下载仓库源码并解压。在群晖 Container Manager 中新增项目，选择直接包含 `Dockerfile` 和 `docker-compose.yml` 的目录，使用已有的 YAML 文件构建并启动。也可以在该目录运行以下命令。

```sh
docker compose up -d --build
docker compose ps
```

首次本地构建需要访问 Docker Hub 和 PyPI。部署、升级和故障排查见 [群晖使用说明](SERIES.md)。上游的镜像、安装脚本和桌面安装包不含追剧改动。

## 追剧规则

### 清晰度和字幕

在「列表 / 任务 → 自动追剧」添加时设置画质，或点击已有订阅的「修改画质」。在「设置 → 豆瓣监测」中设置的规则只用于之后由豆瓣新建的追剧。旧订阅保持自动优选和不限字幕。电影不受影响。

| 清晰度 | 找不到目标画质时 |
| --- | --- |
| 自动优选 | 保留原有选片规则，允许未标清晰度的资源 |
| 仅 4K、仅 1080P、仅 720P | 继续等待，不下载其他画质 |
| 4K 优先，可降至 1080P | 同一集找不到合适的 4K 时可立即选 1080P |
| 1080P 优先，可降至 720P | 同一集找不到合适的 1080P 时可立即选 720P |

「仅标有中文字幕」依据资源名称中的中字、简繁、CHS 等标记筛选，无法验证视频内的实际字幕。已入库或排队的集数不随设置变更而替换，也不会在更高画质出现后自动重下。

### 豆瓣自动追剧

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
