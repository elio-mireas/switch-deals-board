#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Switch 折扣看板 · 数据刷新脚本。
============================================================
把任天堂官方渠道的 Switch / Switch 2 打折信息抓成看板快照
（与仓库里 data/board-snapshot.json 同结构的 meta + rows JSON）。

只收港区 / 日区 / 巴西区、且该区版本支持中文（简体或繁体）的打折游戏，
不设价格上限，按热度排序。全部数据来自任天堂官方渠道。

用法（在仓库根目录执行）：
    python3 scripts/refresh.py --regions HK JP BR --out data/board-snapshot.json
    python3 scripts/refresh.py --regions HK --limit 5 --dry-run   # 冒烟测试
    python3 scripts/refresh.py --regions JP --nsuid 70010000132961 --dry-run

依赖：Python 3.9+，只用标准库。**不登录、不下单、不改区。**

数据来源（每一步的 URL 都写在代码里，见各函数上方的注释）：
  发现
    港区：任天堂香港官方商店「減價」目录
          https://store.nintendo.com.hk/digital-games/current-offers?p=N
          （Magento 店铺，24 款/页约 42 页，默认按下载次数排序＝热度顺序；
           分页参数 p=页码，product_list_limit=每页件数）
    日区：不用特价列表页（脚本渲染、文本里没有商品）；
          以港区发现的游戏 NSUID 为种子，逐款查日区商店商品页
          https://store-jp.nintendo.com/item/software/D{nsuid}
          （另并上 TitleDB 日区目录做种子补全，见 discover_jp）
    巴西区：巴西官方商店特价页
          https://www.nintendo.com/pt-br/store/sales-and-deals/
          （Next.js，商品数据在 __NEXT_DATA__ JSON 里）
  核价：任天堂官方价格接口（非官方文档接口，但公开可用）
          https://api.ec.nintendo.com/v1/price?country={HK|JP|BR}&ids={nsuid}&lang={zh|ja|pt}
          每批最多 50 个 id；区分原价与折后价，并校验折扣起止时间。
          这个接口不能发现折扣、不能给史低，只用来核价。
  中文核对：逐款逐区读该区官方商店标题页，只用该区自己的记录；
          绝不把港区中文推断到日区 / 巴西区。
    港区：https://ec.nintendo.com/HK/zh/titles/{nsuid}（或 /bundles/{nsuid}）
          页面「對應語言」栏：中文 (簡體字）/ 中文 (繁體字）
    日区：日区商店商品页「対応言語」栏：中国語 (簡体字）/ 中国語 (繁体字）
    巴西区：https://www.nintendo.com/pt-br/store/products/{slug}/
          页面 Idiomas 栏：Chinês Simplificado / Chinês Tradicional
          （ec.nintendo.com/BR 的标题页会 307 跳转到 pos-redirect，
           在本环境下经常传输出错，所以巴西区不走 ec 标题页）
          若商店页不可用，退回 TitleDB 该区目录的 languages 字段核对。
  官方中文名：ec 标题页上没有中文标题（实测 0 命中），港区商店目录名也
          不一定是中文；所以中文名优先级是：人工核对的对照表（--title-map，
          格式见 title-zh-mapping.json：每条 {title_en, title_zh}）
          > 旧快照继承 > 港区商店目录名含中文时取用；都没有就留 null，
          绝不自翻。
  汇率：https://open.er-api.com/v6/latest/CNY ，每天刷新时取一次实时汇率；
          不用固定换算系数。人民币价仅供参考，实际付款按商店结算。
  封面：同款游戏跨区共用一张；没有就读该游戏官方商店页 og:image，
          记到行的 cover_url 字段。脚本默认只记 URL，不批量下载图片。
          下载时注意：任天堂图床对不少真 JPEG 返回
          Content-Type: application/octet-stream，**按文件头魔数识别图片
          格式，不要只认 image/* 响应头**（见 image_format_from_magic）。
  Switch 2 标记：官方商店商品页「平台」字段为主；跨世代商品看
          「需要空間」栏是否列出 Nintendo Switch 2 容量；标题含
          Switch 2 版 / Edition 作兜底。
  Metacritic 分数：脚本不抓 MC 分数。读入旧快照，按 (title, region)
          把已有的 mc 与 is_switch2 原样带到新快照里（新游戏 mc 为 null）；
          不要编造分数。
  史低：官方渠道不提供史低，hist_low 一律为空。

已知的坑（实测确认，2026-12-03）：
  1. 港区商店 store.nintendo.com.hk 在纯 HTTP 客户端面前会返回
     AWS WAF 挑战（HTTP 202 + x-amzn-waf-action: challenge + JS 挑战页），
     urllib / curl 拿不到目录内容。脚本会识别挑战并自动退回
     TitleDB 目录 + 官方价格接口的发现路线（与 switch-eshop-radar
     skill 同源），并在日志里明说走了哪条路；热度排名则从旧快照继承，
     新游戏排在最后。想走商店目录路线，需要能过 WAF 的浏览器类抓取器。
  2. ec.nintendo.com 偶尔会在 302/307 跳转时提前断开 chunked 响应，
     urllib 会抛 http.client.IncompleteRead；fetch() 对此做了容忍
     （有 partial 内容就用 partial，并重试）。
  3. 巴西区 ec 标题页固定 307 跳转到
     https://www.nintendo.com/pos-redirect/{nsuid}?l=pt&c=BR，
     且跳转后的响应经常传输出错，所以巴西区中文核对不走 ec，走
     巴西商店商品页（或 TitleDB BR.pt 目录）。
  4. 日区特价列表页是脚本渲染的，文本里没有商品，禁用。
  5. TitleDB 目录来自 https://raw.githubusercontent.com/blawar/titledb/master/
     （{REGION}.{lang}.json），本地缓存 24 小时；目录本身不含折扣信息，
     折扣一律以官方价格接口为准。
  6. 同一游戏在不同区的 NSUID 可能不同（例如 Hela：港区 70010000100025，
     日区 70010000132961），日区种子不能只用港区 NSUID；而且 TitleDB
     日区目录不全（实测 Hela 日区就不在 86MB 的原文件里），所以日区种子
     是旧快照日区链接 + 港区发现 + TitleDB 日区目录三者并集。
  7. 日区行的商店链接用 store-jp 商品页
     https://store-jp.nintendo.com/item/software/D{nsuid}，
     港区 / 巴西区行用 ec.nintendo.com 标题页。
  8. 巴西特价页的商品不在 /store/products/ 链接里（页面上这种链接
     只有导航菜单里的 2 条）：真商品在 __NEXT_DATA__ 的
     merchandisedGrid[*] 和
     pageSections[*].storyModuleOrCuratedProductList[*][*] 里，
     每个商品对象自带 nsuid / name / urlKey / productImage.publicId /
     platform；解析时只认 nsuid 键，demoNsuid（700300…）是试玩版，
     不要碰。封面拼法：https://assets.nintendo.com/image/upload/
     {publicId}.jpg（Cloudinary，不带版本号也能用）。
  9. TitleDB 原文件 80MB 以上（日区 86.9MB），单次抓取容易超时；
     fetch_json 做了 3 次重试、每次 180 秒。日区 store-jp 商品页
     的 meta 标签带 data-react-helmet 等额外属性，og:title / og:image
     必须用宽松正则取；日区标题常是日文原名，旧行继承要按 (区, NSUID)
     查，不要只按标题查。

并发：三个区按 HK → JP → BR 顺序跑（日区种子依赖港区发现结果，
Switch 2 标记跨区共用也依赖港区先跑）；每个区内部用线程池并发抓
商品页。想三区真正并行，把 discover_* 改成各自独立种子即可，结构已
按区拆成独立函数。
"""
import argparse
import concurrent.futures
import datetime as dt
import html
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# ---------------------------------------------------------------------------
# 常量：各区配置
# ---------------------------------------------------------------------------
# region -> (price-api lang, currency, ec host lang, title/bundle path segment)
REGIONS = {
    "HK": {"lang": "zh", "currency": "HKD", "titledb": "HK.zh.json"},
    "JP": {"lang": "ja", "currency": "JPY", "titledb": "JP.ja.json"},
    "BR": {"lang": "pt", "currency": "BRL", "titledb": "BR.pt.json"},
}

PRICE_API = "https://api.ec.nintendo.com/v1/price"
TITLEDB_BASE = "https://raw.githubusercontent.com/blawar/titledb/master/"
RATES_URL = "https://open.er-api.com/v6/latest/CNY"

# 港区商店「減價」目录（Magento 店铺）。默认按下载次数排序＝热度顺序，
# 该顺序就是快照里 popularity_rank 的来源（实测前 12 名与快照 rank 完全一致）。
HK_CATALOG_URL = "https://store.nintendo.com.hk/digital-games/current-offers"
HK_CATALOG_PAGE_SIZE = 24          # 每页 24 款，1000 款约 42 页
HK_CATALOG_MAX_PAGES = 60          # 安全上限，防止分页死循环

# 日区商店商品页（D + 14 位 NSUID）
JP_ITEM_URL = "https://store-jp.nintendo.com/item/software/D{nsuid}"
# 巴西官方商店特价页（Next.js，商品在 __NEXT_DATA__ 里）
BR_SALE_URL = "https://www.nintendo.com/pt-br/store/sales-and-deals/"
BR_SALE_MAX_PAGES = 10
# ec 标题页（港区；巴西区不用，见文件头“已知的坑 3”）
EC_TITLE_URL = "https://ec.nintendo.com/{region}/{lang}/{kind}/{nsuid}"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
NSUID_RE = re.compile(r"(?:700100|700700)\d{8}")
CST = dt.timezone(dt.timedelta(hours=8))
MAX_ROWS = 1500                    # 快照总行数上限

# 并发与礼貌延时
PAGE_WORKERS = 8                   # 商品页抓取线程数
PAGE_SLEEP = 0.25                  # 商品页请求间隔（秒/线程）
PRICE_BATCH_SLEEP = 0.42           # 价格接口每批间隔（秒），与 radar skill 一致


class WAFBlocked(Exception):
    """目标站返回了机器人挑战页（AWS WAF），纯 HTTP 客户端拿不到内容。"""


# ---------------------------------------------------------------------------
# 基础抓取
# ---------------------------------------------------------------------------
def fetch(url, timeout=30, tries=3, accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"):
    """抓一个 URL，返回 (status, headers dict, body bytes)。

    - 识别 AWS WAF 挑战：HTTP 202 + x-amzn-waf-action: challenge，
      或正文含 awsWaf/gokuProps 挑战脚本，抛 WAFBlocked。
    - 容忍 ec.nintendo.com 的 chunked 提前断开：IncompleteRead 有 partial
      内容就用 partial；否则重试。
    """
    headers = {"User-Agent": BROWSER_UA, "Accept": accept}
    if "store.nintendo.com.hk" in url or "nintendo.com" in url:
        headers["Accept-Language"] = "zh-Hant-TW,zh;q=0.9,en;q=0.8"
    last_exc = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if _is_waf_challenge(resp.status, resp.headers, body):
                    raise WAFBlocked(url)
                return resp.status, dict(resp.headers), body
        except WAFBlocked:
            raise
        except urllib.error.HTTPError as e:
            # HTTPError 自带 body：先读出来再判断是不是挑战页
            try:
                body = e.read()
            except Exception:
                body = b""
            if _is_waf_challenge(e.code, e.headers, body):
                raise WAFBlocked(url) from e
            last_exc = e
        except Exception as e:  # IncompleteRead / URLError / 超时等
            partial = getattr(e, "partial", None)
            if partial:  # chunked 提前断开但已拿到部分正文：能用多少用多少
                return 200, {}, partial
            last_exc = e
        time.sleep(1 + attempt)
    raise last_exc


def _is_waf_challenge(status, headers, body):
    if str(headers.get("x-amzn-waf-action", "")).lower() == "challenge":
        return True
    if status == 202 and len(body) < 20000 and (
        b"awsWaf" in body or b"gokuProps" in body or len(body) == 0
    ):
        # 任天堂香港商店对纯 HTTP 客户端回 202：有浏览器头时是 2KB 挑战页，
        # 只有 UA 时是 0 字节空响应——两种都是 WAF 挑战，不是“没有商品”。
        return True
    return False


def fetch_json(url, timeout=180, limit=200_000_000):
    """抓 JSON（价格接口 / 汇率 / TitleDB 目录共用）。

    TitleDB 原文件 80MB 以上，单次抓取容易超时：3 次重试，每次 180 秒。
    """
    last_exc = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Switch-Deals-Board/1.0", "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read(limit + 1)
            if len(data) > limit:
                raise ValueError(f"上游返回超出预期大小：{url}")
            return json.loads(data)
        except Exception as e:
            last_exc = e
            time.sleep(2 + attempt * 2)
    raise last_exc


# ---------------------------------------------------------------------------
# 图片魔数识别（任天堂图床会把真 JPEG 标成 application/octet-stream，
# 所以不要认 Content-Type，只认文件头）
# ---------------------------------------------------------------------------
def image_format_from_magic(head):
    """按文件头返回图片格式：jpeg / png / gif / webp / avif / None。"""
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"AVIF":
        return "avif"
    return None


def check_cover_url(url, timeout=15):
    """只取前 16 字节验证封面 URL 是不是真图片（不下载整图）。
    返回 (格式或 None, 错误信息或 None)。"""
    req = urllib.request.Request(
        url, headers={"User-Agent": BROWSER_UA, "Range": "bytes=0-15"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            head = resp.read(16)
    except urllib.error.HTTPError as e:  # 有些 CDN 不支持 Range，会回 200 全文
        try:
            head = e.read(16)
        except Exception:
            return None, f"HTTP {e.code}"
    except Exception as e:
        return None, str(e)
    fmt = image_format_from_magic(head)
    return fmt, None if fmt else "不是已知图片文件头"


# ---------------------------------------------------------------------------
# 汇率：open.er-api.com，基准 CNY；返回 {货币: 1人民币兑多少该货币的倒数}
# 即 to_cny[HKD] = 1 / rates[HKD]，人民币价 = 原币价 * to_cny。
# ---------------------------------------------------------------------------
def get_rates():
    data = fetch_json(RATES_URL)
    if data.get("result") != "success":
        raise ValueError("汇率源未返回有效结果")
    out = {}
    for region in REGIONS.values():
        cur = region["currency"]
        n = float(data["rates"][cur])
        if not math.isfinite(n) or n <= 0:
            raise ValueError(f"无效的 {cur} 汇率")
        out[cur] = 1.0 / n
    return out, data.get("time_last_update_utc"), data["rates"]


# ---------------------------------------------------------------------------
# TitleDB 目录（与 switch-eshop-radar skill 同源）
# https://raw.githubusercontent.com/blawar/titledb/master/{REGION}.{lang}.json
# 每条：nsuId / name / languages / isDemo / isDlc。本地缓存 24 小时。
# ---------------------------------------------------------------------------
def _normalize(value):
    return unicodedata.normalize("NFKC", str(value)).strip().casefold()


def language_label(langs):
    """TitleDB languages 字段 -> 中文标签（与 radar skill 同一套规则）。"""
    if isinstance(langs, str):
        langs = re.split(r"[,;/、]", langs)
    if not isinstance(langs, (list, tuple)):
        return None
    norm = [_normalize(x).replace("_", "-") for x in langs]
    simp = any(
        x in {"zh-cn", "zh-sg", "chs", "sc", "zhcn"}
        or any(t in x for t in ("hans", "simplified", "简体", "簡體", "簡体"))
        for x in norm
    )
    trad = any(
        x in {"zh-tw", "zh-hk", "zh-mo", "cht", "tc", "zhtw"}
        or any(t in x for t in ("hant", "traditional", "繁体", "繁體"))
        for x in norm
    )
    generic = any(
        x in {"zh", "chi", "zho", "中文", "中国語", "中國語"} or "chinese" in x
        for x in norm
    )
    if simp and trad:
        return "简繁"
    if simp:
        return "简体"
    if trad:
        return "繁体"
    if generic:
        return "中文（未细分）"
    return None


def get_titledb(region, cache_dir, refresh=False):
    """返回 {nsuid: [name, 中文标签]}。失败时用 24 小时内的旧缓存顶上。"""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / (region + "-index.json")
    old = None
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if old and not refresh and time.time() - old["fetched_at"] < 24 * 3600:
        return old["items"], None
    try:
        raw = fetch_json(TITLEDB_BASE + REGIONS[region]["titledb"], timeout=90)
    except Exception as e:
        if old:
            return old["items"], f"目录下载失败，使用旧缓存：{e}"
        raise
    if not isinstance(raw, (dict, list)):
        raise ValueError("地区目录格式变化")
    entries = raw.items() if isinstance(raw, dict) else (
        (e.get("nsuId"), e) for e in raw if isinstance(e, dict)
    )
    items = {}
    for key, e in entries:
        if not isinstance(e, dict) or e.get("isDemo"):
            continue
        nsuid = str(e.get("nsuId") or key or "")
        if not re.fullmatch(r"(?:700100|700700)\d{8}", nsuid):
            continue
        if not isinstance(e.get("name"), str) or not e["name"].strip():
            continue
        if (e.get("isDlc") or e.get("isDLC")) and not nsuid.startswith("700700"):
            continue
        items[nsuid] = [e["name"], language_label(e.get("languages"))]
    if not items:
        raise ValueError("地区目录没有可识别的游戏商品")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"fetched_at": time.time(), "items": items}, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(tmp, path)
    return items, None


# ---------------------------------------------------------------------------
# 官方价格接口：每批最多 50 个 id；只认 sales_status == "onsale" 且
# 折扣在有效期内、折后价 < 原价的。返回 {nsuid: (原价, 折后价, 结束时间)}。
# ---------------------------------------------------------------------------
def _parse_time(s):
    try:
        v = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _amount(obj, currency):
    if not isinstance(obj, dict) or obj.get("currency", currency) != currency:
        return None
    try:
        v = float(obj.get("raw_value"))
        return v if math.isfinite(v) and v >= 0 else None
    except (TypeError, ValueError):
        return None


def price_check(region, nsuids, log, limit_discounted=None, max_scan=2000):
    """批量核价。返回 {nsuid: {"regular": 原价, "sale": 折后价, "end": 结束时间}}。

    limit_discounted：找到这么多款在售打折就提前停（冒烟测试用；不要为了
    找 5 款打折而把 13000 多款全扫一遍）。max_scan：配合 limit 时最多扫
    多少款候选，防止前面的候选里长期没有打折而一直扫下去。
    """
    lang, currency = REGIONS[region]["lang"], REGIONS[region]["currency"]
    out, now = {}, dt.datetime.now(dt.timezone.utc)
    batches_ok = batches_failed = 0
    scanned = 0
    for i in range(0, len(nsuids), 50):
        if limit_discounted is not None and len(out) >= limit_discounted:
            break
        if limit_discounted is not None and scanned >= max_scan:
            log(f"  [{region}] 已扫 {scanned} 款候选仍未集满 {limit_discounted} 款打折，先停")
            break
        batch = nsuids[i : i + 50]
        scanned += len(batch)
        try:
            qs = urllib.parse.urlencode(
                {"country": region, "lang": lang, "ids": ",".join(batch)}
            )
            payload = fetch_json(f"{PRICE_API}?{qs}", timeout=30)
            if not isinstance(payload.get("prices"), list) or payload.get("country", region) != region:
                raise ValueError("商店返回的价格结构或地区不符")
        except Exception as e:
            batches_failed += 1
            log(f"  [{region}] 价格接口第 {i // 50 + 1} 批失败：{e}")
            if batches_failed >= 3 and not batches_ok:
                break
            time.sleep(1)
            continue
        batches_ok += 1
        for item in payload["prices"]:
            if not isinstance(item, dict) or item.get("sales_status") != "onsale":
                continue
            n = str(item.get("title_id", ""))
            if n not in batch:
                continue
            regular = _amount(item.get("regular_price"), currency)
            disc = item.get("discount_price") or {}
            sale = _amount(disc, currency)
            if regular is None or sale is None or sale >= regular:
                continue
            start = _parse_time(disc.get("start_datetime"))
            end = _parse_time(disc.get("end_datetime"))
            if (start and start > now) or (end and now >= end):
                continue  # 折扣不在有效期内
            out[n] = {"regular": regular, "sale": sale, "end": end}
        if i + 50 < len(nsuids):
            time.sleep(PRICE_BATCH_SLEEP)
    log(f"  [{region}] 价格接口：{batches_ok} 批成功，{batches_failed} 批失败，"
        f"{len(out)} 款在售打折")
    return out


# ---------------------------------------------------------------------------
# 商店页解析：中文、封面、Switch 2 标记
# 各区语言栏的写法（实测）：
#   港区 ec 页「對應語言」：中文 (簡體字） / 中文 (繁體字）
#   日区商店页「対応言語」：中国語 (簡体字） / 中国語 (繁体字）
#   巴西商店页 Idiomas：Chinês Simplificado / Chinês Tradicional
# ---------------------------------------------------------------------------
def classify_chinese(text):
    """从一段语言栏文本判断中文支持。返回 (simp, trad)。"""
    t = unicodedata.normalize("NFKC", text)
    simp = bool(
        re.search(r"簡體|简体|簡体|Simplificado|Simplified|simplified|简体字|簡體字", t)
        or re.search(r"中国語\s*\(\s*簡体字\s*\)", t)
        or re.search(r"中文\s*\(\s*簡體字\s*\)", t)
    )
    trad = bool(
        re.search(r"繁體|繁体|Tradicional|Traditional|traditional|繁體字|繁体字", t)
        or re.search(r"中国語\s*\(\s*繁体字\s*\)", t)
        or re.search(r"中文\s*\(\s*繁體字\s*\)", t)
    )
    # “Chinês” 单独出现（不带 Simplificado/Tradicional）算“中文（未细分）”
    generic = bool(re.search(r"Chinês(?!\s+(Simplificado|Tradicional))", t)) or "中文" in t
    return simp, trad, generic


def chinese_support_label(simp, trad, generic):
    if simp and trad:
        return "简体+繁体"
    if simp:
        return "简体中文"
    if trad:
        return "繁体中文"
    if generic:
        return "中文（未细分）"
    return None


def _meta_content(html_text, prop):
    # 注意：有些页面（日区 store-jp）的 meta 标签带 data-react-helmet 等
    # 额外属性，property 不一定紧跟 <meta，所以用宽松匹配
    m = re.search(
        r'<meta[^>]*property="%s"[^>]*content="([^"]+)"' % re.escape(prop),
        html_text,
    )
    return html.unescape(m.group(1)) if m else None


def _strip_tags(s):
    return re.sub(r"<[^>]+>", " ", s or "")


def parse_ec_page(html_text):
    """解析 ec.nintendo.com 标题页（港区用）。

    返回 dict：title / chinese（标签或 None）/ cover_url / is_switch2。
    is_switch2 看「需要空間」表里有没有 Nintendo Switch 2 一行。
    注意：这页上没有中文标题，title_zh 不能从这里拿（实测 0 命中）。
    """
    title = _meta_content(html_text, "og:title") or ""
    title = re.sub(r"｜下載版軟體｜任天堂$", "", title).strip()
    cover = _meta_content(html_text, "og:image")
    # 對應語言栏：取该栏后面的 <ul> 文本
    chinese = None
    m = re.search(r"對應語言.*?<ul>(.*?)</ul>", html_text, re.S)
    if m:
        simp, trad, generic = classify_chinese(_strip_tags(m.group(1)))
        chinese = chinese_support_label(simp, trad, generic)
    # 需要空間表：取该栏后面一段，看有没有 Nintendo Switch 2 一行。
    # 找不到该栏说明解析失败，返回 None（未知），不要谎报 False，
    # 否则会挡住旧快照 / 跨区共用的继承。
    is_switch2 = None
    sec = re.search(r"需要空間(.{0,4000})", html_text, re.S)
    if sec:
        is_switch2 = "Nintendo Switch 2" in sec.group(1)
    if not is_switch2 and "Nintendo Switch 2 Edition" in title:
        is_switch2 = True
    return {"title": title or None, "chinese": chinese, "cover_url": cover,
            "is_switch2": is_switch2}


def parse_jp_page(html_text):
    """解析日区商店商品页。返回 dict：chinese / cover_url / is_switch2 / title。"""
    title = _meta_content(html_text, "og:title")
    cover = _meta_content(html_text, "og:image")
    chinese = None
    m = re.search(r"対応言語</th>\s*<td[^>]*>(.*?)</td>", html_text, re.S)
    if m:
        simp, trad, generic = classify_chinese(_strip_tags(m.group(1)))
        chinese = chinese_support_label(simp, trad, generic)
    # 日区页没有干净的平台字段：标题含 Switch 2 才敢说是，否則返回 None
    # （未知），交给旧快照继承 / 跨区共用，不要谎报 False
    is_switch2 = True if (title and "Switch 2" in title) else None
    return {"title": title or None, "chinese": chinese, "cover_url": cover,
            "is_switch2": is_switch2}


def parse_br_product_page(html_text):
    """解析巴西商店商品页。返回 dict：chinese / cover_url / is_switch2。"""
    cover = _meta_content(html_text, "og:image")
    chinese = None
    m = re.search(r"Idiomas.{0,600}?(Chinês[^<]{0,80})", html_text, re.S)
    if m:
        simp, trad, generic = classify_chinese(m.group(0))
        chinese = chinese_support_label(simp, trad, generic)
    title = _meta_content(html_text, "og:title")
    # 巴西商店页 og:title 自带站名后缀，去掉（旧快照标题就是干净的游戏名）
    if title:
        title = re.sub(r"\s*[-–—]\s*Site Oficial da Nintendo para Brasil\s*$", "", title).strip()
    # 标题含 Switch 2 才敢说是，否则返回 None（未知），交给旧快照继承 /
    # 跨区共用，不要谎报 False
    is_switch2 = True if (title and "Switch 2" in title) else None
    return {"title": title or None, "chinese": chinese, "cover_url": cover,
            "is_switch2": is_switch2}


# ---------------------------------------------------------------------------
# 发现
# ---------------------------------------------------------------------------
def _ec_links_in_order(html_text):
    """从一段 HTML 里按出现顺序抽 ec.nintendo.com 的商品链接 -> [nsuid]。
    港区商店目录的商品都链到 ec 标题页，NSUID 就在 URL 里。"""
    found, seen = [], set()
    for m in re.finditer(
        r"https://ec\.nintendo\.com/HK/zh/(?:titles|bundles)/(\d{14})", html_text
    ):
        n = m.group(1)
        if n not in seen:
            seen.add(n)
            found.append(n)
    return found


def discover_hk_storefront(log, limit=None):
    """港区商店「減價」目录逐页翻。

    返回 ([nsuid 按热度顺序], {nsuid: 目录名})。
    目录默认按下载次数排序，该顺序就是快照 popularity_rank 的来源。
    商店是 Magento：p=页码，product_list_limit=每页件数。
    遇到 WAF 挑战抛 WAFBlocked（调用方决定是否退回 TitleDB 路线）。
    limit：冒烟测试用，集满 N 款就停，不用翻完 42 页。
    """
    all_ids, names, page = [], {}, 1
    while page <= HK_CATALOG_MAX_PAGES:
        url = (f"{HK_CATALOG_URL}?p={page}"
               f"&product_list_limit={HK_CATALOG_PAGE_SIZE}")
        _st, _h, body = fetch(url)
        text = body.decode("utf-8", "replace")
        ids = _ec_links_in_order(text)
        if not ids:
            break
        # 目录名：取链接附近的 title 属性 / 文本（有中文名时就是官方中文名）
        for m in re.finditer(
            r'<a[^>]*href="https://ec\.nintendo\.com/HK/zh/(?:titles|bundles)/(\d{14})"[^>]*>'
            r"(?:.*?<[^>]+>)*\s*([^<]{1,120})",
            text,
        ):
            names.setdefault(m.group(1), html.unescape(m.group(2)).strip())
        new = [n for n in ids if n not in all_ids]
        all_ids.extend(new)
        log(f"  [HK] 目录第 {page} 页：{len(ids)} 款（累计 {len(all_ids)}）")
        if limit is not None and len(all_ids) >= limit:
            break
        if len(ids) < HK_CATALOG_PAGE_SIZE:
            break  # 最后一页
        page += 1
        time.sleep(0.3)
    if not all_ids:
        raise ValueError("港区商店目录一页商品都没读到")
    return all_ids, names


def discover_hk_titledb(cache_dir, log):
    """退回路线：TitleDB 港区目录 + 官方价格接口发现打折游戏。
    与 switch-eshop-radar skill 同源；热度排名无法从目录得到，
    由调用方从旧快照继承（新游戏排最后）。"""
    items, warning = get_titledb("HK", cache_dir)
    if warning:
        log(f"  [HK] {warning}")
    return list(items.keys()), items


def discover_br_sale(log):
    """巴西官方商店特价页：解析 __NEXT_DATA__，抽商品 {nsuid, slug, title}。

    返回 ([nsuid], {nsuid: {"slug":..., "title":..., "cover_url":...}})。
    特价页可能分页：尝试 ?page=N，直到某页没有新 NSUID 为止。
    """
    all_ids, info, page = [], {}, 1
    while page <= BR_SALE_MAX_PAGES:
        url = BR_SALE_URL if page == 1 else f"{BR_SALE_URL}?page={page}"
        _st, _h, body = fetch(url)
        text = body.decode("utf-8", "replace")
        # __NEXT_DATA__ 有 2MB+，不用正则 .*? 全文扫，直接定位后 raw_decode
        start = text.find('<script id="__NEXT_DATA__" type="application/json">')
        if start < 0:
            log(f"  [BR] 第 {page} 页没找到 __NEXT_DATA__，停止")
            break
        start = text.find(">", start) + 1
        try:
            data, _end = json.JSONDecoder().raw_decode(text[start:])
        except ValueError:
            log(f"  [BR] 第 {page} 页 __NEXT_DATA__ 解析失败，停止")
            break
        found = _br_products_from_next_data(data)
        new = [n for n in found if n not in info]
        for n in new:
            info[n] = found[n]
            all_ids.append(n)
        log(f"  [BR] 特价页第 {page} 页：{len(found)} 款（累计 {len(all_ids)}）")
        if not new:
            break
        page += 1
        time.sleep(0.3)
    return all_ids, info


def _br_products_from_next_data(data):
    """递归扫 __NEXT_DATA__，找带 nsuid 键的商品对象。

    实测结构（2026-12-03）：特价商品在
    props.pageProps.page.content.merchandisedGrid[*] 和
    pageSections[*].storyModuleOrCuratedProductList[*][*] 里，
    每个商品对象自带 nsuid / name / urlKey（商店链接 slug）/
    productImage.publicId（Cloudinary 封面）/ platform 等字段。
    注意：页面上 /store/products/ 链接只有导航菜单里的 2 条，
    不能靠它找商品（旧写法因此只找到 2 款）；demoNsuid（700300…）
    是试玩版编号，不要碰，只认 nsuid 键。
    """
    out = {}

    def walk(o):
        if isinstance(o, dict):
            nsuid = o.get("nsuid")
            if isinstance(nsuid, str) and re.fullmatch(r"(?:700100|700700)\d{8}", nsuid):
                img = o.get("productImage") if isinstance(o.get("productImage"), dict) else None
                pub = img.get("publicId") if isinstance(img, dict) else None
                plat = json.dumps(
                    {k: o.get(k) for k in ("platform", "platformCode", "currentSystems", "fullNamePlatform")
                     if o.get(k) is not None},
                    ensure_ascii=False,
                )
                out.setdefault(nsuid, {
                    "slug": o.get("urlKey") if isinstance(o.get("urlKey"), str) else None,
                    "title": o.get("name") if isinstance(o.get("name"), str) else None,
                    "cover_url": (f"https://assets.nintendo.com/image/upload/{pub}.jpg"
                                  if isinstance(pub, str) and pub else None),
                    "is_switch2": ("Switch 2" in plat) if plat else None,
                })
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    return out


# ---------------------------------------------------------------------------
# 每个区的处理
# ---------------------------------------------------------------------------
def _kind(nsuid):
    return "bundles" if nsuid.startswith("700700") else "titles"


def _cny(local, to_cny):
    return round(local * to_cny, 2)


def enrich_titles(region, nsuids, prices, titledb_items, title_map, old_rows,
                  cover_by_nsuid, is_s2_by_nsuid, log, limit=None, old_by_nsuid=None):
    """对一批已核价的游戏做商品页核对（中文 / 封面 / Switch 2），拼成行。

    prices: {nsuid: {"regular","sale","end"}}；只处理 prices 里有的。
    titledb_items: {nsuid: [name, 中文标签]}（没有时为 None）。
    title_map: {title_en: title_zh} 人工对照表。
    old_rows: {(title, region): 旧行}，用于继承 title_zh / mc / is_switch2 / rank。
    old_by_nsuid: {(region, nsuid): 旧行}，优先用它查（标题写法各区不同，
    NSUID 最稳；查到旧行时标题也用旧行的，保持看板标题一致）。
    cover_by_nsuid / is_s2_by_nsuid: 跨区共享缓存（同款跨区共用）。
    """
    currency = REGIONS[region]["currency"]
    lang = REGIONS[region]["lang"]
    todo = [n for n in nsuids if n in prices]
    if limit is not None:
        todo = todo[:limit]

    def page_url(n):
        if region == "JP":
            return JP_ITEM_URL.format(nsuid=n)
        if region == "BR":
            return None  # 巴西区商品页 URL 由 slug 定，见下
        return EC_TITLE_URL.format(region=region, lang=lang, kind=_kind(n), nsuid=n)

    def work(n):
        name = (titledb_items or {}).get(n, [None, None])[0]
        try:
            if region == "BR":
                return n, _enrich_br(n, name)
            url = page_url(n)
            _st, _h, body = fetch(url)
            text = body.decode("utf-8", "replace")
            parsed = parse_ec_page(text) if region == "HK" else parse_jp_page(text)
            return n, {"parsed": parsed, "error": None}
        except Exception as e:
            return n, {"parsed": None, "error": str(e)}

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=PAGE_WORKERS) as pool:
        futs = {pool.submit(work, n): n for n in todo}
        for fut in concurrent.futures.as_completed(futs):
            n, res = fut.result()
            results[n] = res
            time.sleep(PAGE_SLEEP / PAGE_WORKERS)

    rows = []
    for n in todo:
        price = prices[n]
        res = results.get(n) or {}
        parsed, err = res.get("parsed"), res.get("error")
        if err:
            log(f"  [{region}] {n} 商品页抓取失败：{err}（用 TitleDB 兜底）")
        # --- 中文：商店页优先，TitleDB 该区目录兜底 ---
        chinese = (parsed or {}).get("chinese")
        if not chinese and titledb_items and n in titledb_items:
            label = titledb_items[n][1]
            chinese = {"简繁": "简体+繁体", "简体": "简体中文",
                       "繁体": "繁体中文"}.get(label) if label else None
        if not chinese:
            continue  # 该区版本不支持中文，不收
        # --- 标题与中文名 ---
        title = (parsed or {}).get("title") or (titledb_items or {}).get(n, [None])[0] or n
        # 旧快照查法（按优先级）：先按 (区, NSUID) 查——最稳，标题写法
        # 各区不同也不怕；查不到再按商店页标题 / TitleDB 英文名试一次
        old = (old_by_nsuid or {}).get((region, n))
        if old is None:
            for cand in {title, (titledb_items or {}).get(n, [None])[0]}:
                if cand:
                    old = old_rows.get((cand, region))
                    if old:
                        break
        # 查到旧行就用旧行的标题（保持看板标题一致，例如日区 Hela
        # 商店页标题是日文「Hela：ちいさなねずみと魔法の森」，旧行是 Hela）
        if old is not None and old.get("title"):
            title = old["title"]
        # 中文名优先级：人工对照表 > 旧快照继承 > 港区目录名（在外层补）；
        # ec 标题页上没有中文标题（实测 0 命中），绝不自翻
        title_zh = None
        if title_map:
            for key in (title, (titledb_items or {}).get(n, [None])[0]):
                if key and key in title_map:
                    title_zh = title_map[key]
                    break
        if title_zh is None and old is not None:
            title_zh = old.get("title_zh")
        # --- 封面：同款跨区共用；没有就记本页 og:image ---
        cover = cover_by_nsuid.get(n) or (parsed or {}).get("cover_url")
        if cover:
            cover_by_nsuid.setdefault(n, cover)
        # --- Switch 2：本页信号优先，否则用跨区已确认的值，否则继承旧快照 ---
        is_s2 = (parsed or {}).get("is_switch2")
        if is_s2 is None and n in is_s2_by_nsuid:
            is_s2 = is_s2_by_nsuid[n]
        if is_s2:
            is_s2_by_nsuid[n] = True
        if is_s2 is None and old is not None:
            is_s2 = old.get("is_switch2")
        if is_s2 is None:
            is_s2 = False
        regular, sale = price["regular"], price["sale"]
        rows.append({
            "title": title,
            "title_zh": title_zh,
            "region": region,
            "currency": currency,
            "regular_local": regular,
            "discount_local": sale,
            "discount_pct": round((1 - sale / regular) * 100) if regular else 0,
            "price_cny": None,  # 汇率换算在外层统一做
            "regular_cny": None,
            "chinese_support": chinese,
            "mc": old.get("mc") if old else None,  # 只继承，不抓分
            "is_switch2": bool(is_s2),
            "popularity_rank": old.get("popularity_rank") if old else None,
            # 商店链接：日区行用 store-jp 商品页（快照里就是这个格式），
            # 港区 / 巴西区用 ec.nintendo.com 标题页
            "eshop_url": (f"https://store-jp.nintendo.com/item/software/D{n}"
                          if region == "JP"
                          else f"https://ec.nintendo.com/{region}/{lang}/{_kind(n)}/{n}"),
            "cover_url": cover,
            "at_hist_low": False,
            "hist_low_cny": None,
            "_nsuid": n,
            "_regular": regular,
            "_sale": sale,
        })
    return rows


def _enrich_br(nsuid, name):
    """巴西区：先拿 __NEXT_DATA__ 里记下的 slug 拼商品页；拼不出就返回空解析
    （中文改由 TitleDB BR.pt 兜底）。"""
    slug = BR_SLUG_BY_NSUID.get(nsuid)
    if not slug:
        return {"parsed": None, "error": "特价页里没有该游戏的商品链接"}
    url = f"https://www.nintendo.com/pt-br/store/products/{slug}/"
    _st, _h, body = fetch(url)
    text = body.decode("utf-8", "replace")
    return {"parsed": parse_br_product_page(text), "error": None}


BR_SLUG_BY_NSUID = {}  # 发现阶段填：{nsuid: slug}


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def load_old_snapshot(path):
    """返回 ((title, region) -> 行, (region, nsuid) -> 行)。

    第二个索引是关键：各区标题写法可能不同（日区标题常是日文原名，
    如 Hela 日区叫「Hela：ちいさなねずみと魔法の森」），按标题查旧行
    会查不到；但 NSUID 在 eshop_url 尾部是稳定的，按 (区, NSUID) 查
    一定能对上旧行的 mc / title_zh / 热度排名。
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = {(r.get("title"), r.get("region")): r for r in data.get("rows", [])}
        by_nsuid = {}
        for r in data.get("rows", []):
            m = re.search(r"D?(\d{14})$", r.get("eshop_url") or "")
            if m and r.get("region"):
                by_nsuid[(r["region"], m.group(1))] = r
        return rows, by_nsuid
    except (OSError, ValueError):
        return {}, {}


def load_title_map(path):
    """人工中文名对照表：[{"title_en":..., "title_zh":...}] -> {en: zh}。"""
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"中文名对照表读不到 {path}：{e}", file=sys.stderr)
        return {}
    out = {}
    items = data if isinstance(data, list) else data.get("rows", [])
    for e in items:
        if isinstance(e, dict) and e.get("title_en"):
            out[e["title_en"]] = e.get("title_zh")
    return out


def run(args, log):
    cache_dir = Path(args.cache_dir)
    to_cny, fx_updated, fx_raw = get_rates()
    log(f"汇率（open.er-api.com，{fx_updated}）："
        f"JPY {1/to_cny['JPY']:.4f}/¥, HKD {1/to_cny['HKD']:.4f}/¥, "
        f"BRL {1/to_cny['BRL']:.4f}/¥")
    old_path = args.old_snapshot or args.out
    old_rows, old_by_nsuid = load_old_snapshot(old_path) if old_path else ({}, {})
    log(f"旧快照 {old_path}：{len(old_rows)} 行（用于继承 mc / is_switch2 / 热度排名）")
    title_map = load_title_map(args.title_map)
    log(f"中文名对照表：{len(title_map)} 条")

    cover_by_nsuid, is_s2_by_nsuid = {}, {}
    all_rows, errors = [], []
    max_rank = max(
        (r.get("popularity_rank") or 0 for r in old_rows.values()), default=0
    )

    # ---------------- 港区 ----------------
    if "HK" in args.regions:
        try:
            hk_ids, hk_names = discover_hk_storefront(log, limit=args.limit)
            log(f"  [HK] 商店目录路线：{len(hk_ids)} 款")
            hk_titledb = None
            try:
                hk_titledb, _w = get_titledb("HK", cache_dir)
            except Exception as e:
                log(f"  [HK] TitleDB 目录下载失败（仅影响英文标题兜底）：{e}")
        except WAFBlocked:
            log("  [HK] 商店目录被 AWS WAF 挑战拦截，退回 TitleDB + 价格接口路线")
            hk_ids, hk_items = discover_hk_titledb(cache_dir, log)
            hk_titledb = hk_items
            hk_names = {}
            log(f"  [HK] TitleDB 路线：{len(hk_ids)} 款候选")
        except Exception as e:
            errors.append(f"HK 发现失败：{e}")
            hk_ids, hk_titledb, hk_names = [], None, {}
        if args.nsuid:
            hk_ids = [n for n in hk_ids if n == args.nsuid]
        hk_prices = price_check("HK", hk_ids, log, limit_discounted=args.limit) if hk_ids else {}
        hk_rows = enrich_titles(
            "HK", hk_ids, hk_prices, hk_titledb, title_map, old_rows,
            cover_by_nsuid, is_s2_by_nsuid, log, old_by_nsuid=old_by_nsuid,
        )
        # 热度排名：商店目录顺序就是排名；TitleDB 路线则继承旧排名，新游戏排最后
        for i, row in enumerate(hk_rows):
            if row["popularity_rank"] is None:
                max_rank += 1
                row["popularity_rank"] = max_rank
            # 目录名是中文时可作中文名候选（仅当对照表没给时）
            if not row["title_zh"]:
                cand = hk_names.get(row["_nsuid"])
                if cand and re.search(r"[\u4e00-\u9fff]", cand) and cand != row["title"]:
                    row["title_zh"] = cand
        all_rows.extend(hk_rows)
        log(f"  [HK] 成行 {len(hk_rows)} 行")

    # ---------------- 日区 ----------------
    if "JP" in args.regions:
        try:
            # 日区种子 = 旧快照里的日区 NSUID + 港区发现的 NSUID + TitleDB 日区目录。
            # 注意：同一游戏在不同区的 NSUID 可能不同（例如 Hela：港区
            # 70010000100025，日区 70010000132961），所以不能只用港区 NSUID；
            # 而 TitleDB 日区目录也不全（实测 Hela 日区就不在里面，2026-12-03），
            # 所以旧快照里的日区链接也要作为种子。
            seeds = []
            for (_t, _r), _row in old_rows.items():
                if _r == "JP":
                    _m = re.search(r"D?(\d{14})$", _row.get("eshop_url") or "")
                    if _m and _m.group(1) not in seeds:
                        seeds.append(_m.group(1))
            if "HK" in args.regions and all_rows:
                for r in all_rows:
                    if r["region"] == "HK" and r["_nsuid"] not in seeds:
                        seeds.append(r["_nsuid"])
            jp_items, _w = get_titledb("JP", cache_dir)
            for n in jp_items:
                if n not in seeds:
                    seeds.append(n)
            log(f"  [JP] 种子 {len(seeds)} 款（旧快照日区 + 港区发现 + TitleDB 日区目录）")
            if args.nsuid:
                seeds = [n for n in seeds if n == args.nsuid]
            jp_prices = price_check("JP", seeds, log, limit_discounted=args.limit) if seeds else {}
            jp_rows = enrich_titles(
                "JP", seeds, jp_prices, jp_items, title_map, old_rows,
                cover_by_nsuid, is_s2_by_nsuid, log, old_by_nsuid=old_by_nsuid,
            )
            # 日区行热度排名：沿用同款港区行的排名（快照里各区同款排名相同）
            hk_rank = {r["_nsuid"]: r["popularity_rank"] for r in all_rows if r["region"] == "HK"}
            for row in jp_rows:
                if row["popularity_rank"] is None:
                    row["popularity_rank"] = hk_rank.get(row["_nsuid"])
            all_rows.extend(jp_rows)
            log(f"  [JP] 成行 {len(jp_rows)} 行")
        except Exception as e:
            errors.append(f"JP 失败：{e}")
            log(f"  [JP] 失败：{e}")

    # ---------------- 巴西区 ----------------
    if "BR" in args.regions:
        try:
            br_ids, br_info = discover_br_sale(log)
            for n, info in br_info.items():
                if info.get("slug"):
                    BR_SLUG_BY_NSUID[n] = info["slug"]
                if info.get("cover_url"):
                    cover_by_nsuid.setdefault(n, info["cover_url"])
                # 特价页商品对象的 platform 字段含 Switch 2 时，先记进跨区共享
                # 缓存，供 enrich 里 Switch 2 标记用
                if info.get("is_switch2"):
                    is_s2_by_nsuid[n] = True
            br_items, _w = get_titledb("BR", cache_dir)
            if args.nsuid:
                br_ids = [n for n in br_ids if n == args.nsuid]
            br_prices = price_check("BR", br_ids, log, limit_discounted=args.limit) if br_ids else {}
            br_rows = enrich_titles(
                "BR", br_ids, br_prices, br_items, title_map, old_rows,
                cover_by_nsuid, is_s2_by_nsuid, log, old_by_nsuid=old_by_nsuid,
            )
            hk_rank = {r["_nsuid"]: r["popularity_rank"] for r in all_rows if r["region"] == "HK"}
            for row in br_rows:
                if row["popularity_rank"] is None:
                    row["popularity_rank"] = hk_rank.get(row["_nsuid"])
            all_rows.extend(br_rows)
            log(f"  [BR] 成行 {len(br_rows)} 行")
        except Exception as e:
            errors.append(f"BR 失败：{e}")
            log(f"  [BR] 失败：{e}")

    # ---------------- 汇率换算、去重、上限 ----------------
    seen, rows = set(), []
    for row in sorted(all_rows, key=lambda r: (r["popularity_rank"] is None, r["popularity_rank"] or 0)):
        key = (row["title"], row["region"])
        if key in seen:
            continue
        seen.add(key)
        row["price_cny"] = _cny(row["_sale"], to_cny[row["currency"]])
        row["regular_cny"] = _cny(row["_regular"], to_cny[row["currency"]])
        del row["_nsuid"], row["_regular"], row["_sale"]
        rows.append(row)
    rows = rows[:MAX_ROWS]

    from collections import Counter
    per_region = dict(Counter(r["region"] for r in rows))
    meta = {
        "exported_at": dt.datetime.now(CST).isoformat(timespec="seconds"),
        "source": "switch-deals-board refresh.py（官方渠道：任天堂商店 + 官方价格接口）",
        "total_rows": len(rows),
        "per_region": per_region,
        "with_mc": sum(1 for r in rows if r.get("mc") is not None),
        "mc_gt_70": sum(1 for r in rows if r.get("mc") is not None and r["mc"] > 70),
        "switch2_rows": sum(1 for r in rows if r.get("is_switch2")),
        "rates": {"brl_per_cny": fx_raw["BRL"], "hkd_per_cny": fx_raw["HKD"],
                  "jpy_per_cny": fx_raw["JPY"], "source_updated_at": fx_updated},
        "errors": errors,
        "notes": [
            "image_url 未导出：原值是本平台内部 blob 路径，不可移植；封面见 cover_url（官方商店页 og:image），下载时按文件头魔数识别图片格式，不要只认 image/* 响应头。",
            "hist_low 一律为空：官方渠道不提供史低。",
            "mc 为人工核对数据，只从旧快照继承；null 表示未核对，不是 0 分。",
            "price_cny 按本次实时汇率换算，仅供参考。",
        ],
    }
    return {"meta": meta, "rows": rows}


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Switch 折扣看板数据刷新：官方渠道抓取三区中文折扣游戏，输出快照 JSON。"
    )
    p.add_argument("--regions", nargs="+", choices=list(REGIONS), default=list(REGIONS))
    p.add_argument("--out", type=Path, default=Path("data/board-snapshot.json"))
    p.add_argument("--old-snapshot", type=Path, default=None,
                   help="用于继承 mc / is_switch2 / 热度排名的旧快照；默认用 --out 指向的文件（如果存在）")
    p.add_argument("--title-map", type=Path, default=None,
                   help="人工中文名对照表 JSON（每条 {title_en, title_zh}）")
    p.add_argument("--cache-dir", type=Path,
                   default=Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "switch-deals-board")
    p.add_argument("--limit", type=int, default=None, help="每区找到 N 款在售打折就停（冒烟测试用）")
    p.add_argument("--nsuid", type=str, default=None, help="只处理指定 NSUID（14 位，调试用）")
    p.add_argument("--check-covers", action="store_true",
                   help="只取前 16 字节验证 cover_url 是不是真图片（不下载整图）")
    p.add_argument("--dry-run", action="store_true", help="只打印统计，不写文件")
    args = p.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        p.error("--limit 须为正整数")
    if args.nsuid and not re.fullmatch(r"\d{14}", args.nsuid):
        p.error("--nsuid 须为 14 位数字")
    args.regions = list(dict.fromkeys(args.regions))
    logs = []
    log = lambda msg: (print(msg, file=sys.stderr), logs.append(msg))

    try:
        data = run(args, log)
    except Exception as e:
        print(f"刷新失败：{e}", file=sys.stderr)
        return 1

    rows = data["rows"]
    print(f"总计 {len(rows)} 行：{data['meta']['per_region']}，"
          f"有 MC 分 {data['meta']['with_mc']} 行，其中 >70 分 "
          f"{data['meta']['mc_gt_70']} 行，Switch 2 {data['meta']['switch2_rows']} 行")
    if data["meta"]["errors"]:
        print("警告：" + "；".join(data["meta"]["errors"]), file=sys.stderr)
    for row in rows[:5]:
        print(f"  {row['region']} {row['title']} / {row['title_zh']} "
              f"¥{row['price_cny']} -{row['discount_pct']}% mc={row['mc']} "
              f"s2={row['is_switch2']} {row['chinese_support']}")

    if args.check_covers:
        bad = 0
        for row in rows:
            url = row.get("cover_url")
            if not url:
                continue
            fmt, err = check_cover_url(url)
            if not fmt:
                bad += 1
                print(f"  封面异常 {row['title']}：{url[:80]}… {err}", file=sys.stderr)
        print(f"封面检查：{sum(1 for r in rows if r.get('cover_url'))} 个 URL，{bad} 个异常")

    if args.dry_run:
        print("dry-run：未写文件")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, args.out)
    print(f"已写入 {args.out}（{len(rows)} 行）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
