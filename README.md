# Switch 折扣看板

Nintendo Switch / Switch 2 三区（港区 / 日区 / 巴西区）中文折扣看板：官方渠道抓取打折游戏、核价、核中文、换算人民币、补 Metacritic 分数、卡带式界面。

## 怎么用

- `index.html`：独立静态页面（无后端），打开即看；已开 GitHub Pages：https://elio-mireas.github.io/switch-deals-board/
- `scripts/refresh.py`：可运行的数据刷新脚本（Python 3.9+，只用标准库），跑一次重新生成 `data/board-snapshot.json`：`python3 scripts/refresh.py --regions HK JP BR --out data/board-snapshot.json`
- `SKILL.md`：看板的完整做法（数据管线 + 数据模型 + 界面 + 日报），交给任何 AI 都能按它重建整个看板。
- `data/board-snapshot.json`：当前全量数据快照（817 行，港 515 / 日 165 / 巴 137），可直接渲染；跑一次刷新即得最新数据。
- 封面需按每行的 `eshop_url` 读官方商店页 `og:image` 重新下载（快照里不含可移植的封面链接；刷新脚本会把封面 URL 记到行的 `cover_url` 字段）。

## 数据规则

- 只收港 / 日 / 巴三区、该区版本支持中文的打折游戏，不设价格上限，按热度排序，每天刷新。
- 价格与中文全部走任天堂官方渠道核对（官方价格接口 + 官方商店标题页），不登录、不下单。
- Metacritic 分数人工核对，只补热门前 60 款与新上架现查的款；查不到的留空，不编造。
