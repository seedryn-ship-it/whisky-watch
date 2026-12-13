# whisky-watch

스프링뱅크(로컬발리·그린시슬 포함), 헤이즐번, 롱로우, 키커런과 고숙성/희귀 라인업을 해외 샵에서 주기적으로 확인하고,
**상품가 + 한국행 배송비 + 한국 수입 세금**을 합친 도착가가 **그 상품의 역대 최저가를 실제로 갱신**하면(목표가를 따로 정해 둔 상품은 그 가격 이하가 되면) 텔레그램으로 알려줍니다.
GitHub Actions 에서 돌아가므로 PC를 켜 둘 필요가 없습니다.

## 도착가 계산

1. 샵 표시가에서 현지 VAT를 뺍니다(한국 수출은 VAT 면제). 샵별 `strip_vat`
2. 환율(ECB 기준, frankfurter.dev → open.er-api.com 폴백)로 원화 환산, 카드 수수료가 있으면 `fx_card_markup_pct` 가산
3. 한국 세금(관세청 예상세액 조회와 같은 순서)
   - 관세 = 과세가격 × 20%
   - 주세 = (과세가격 + 관세) × 72%
   - 교육세 = 주세 × 30%
   - 부가세 = (과세가격 + 관세 + 주세 + 교육세) × 10%
   - 과세가격: 물품가 150달러 이하는 물품가만, 초과는 물품가 + 한국행 운임
   - 1L 이하 1병·물품가 150달러 이하는 소액면세로 **관세·부가세만 면제**, 주세·교육세는 부과

`python -m whiskywatch tax --price 120 --currency GBP --strip-vat 0.2 --shipping 30` 으로 임의의 가격을 계산해 볼 수 있으니
[관세청 예상세액 조회](https://www.customs.go.kr/kcs/ad/tax/BuyTaxCalculation.do) 결과와 한 번 맞춰 보세요.

## 알림 기준: '역대 최저가 갱신'

- 같은 상품(증류소·숙성·에디션 토큰·연도·배치·용량이 같은 키)의 **(샵·상품·일) 단위 최저 도착가**를 최근 180일(`baseline_days`) 모아 두고,
  그중 가장 쌌던 값(역대 최저가)을 기준으로 삼습니다. 지금 가격이 **그 역대 최저가보다 실제로 더 쌀 때만** 알립니다.
  예전에는 "최근 중앙값보다 5% 싸면" 알렸는데, 가격이 안 변해도 계속 울리는 경우가 많아 이 방식으로 바꿨습니다
  (`alert.discount_pct` 값은 더 이상 알림 로직에 쓰이지 않습니다).
- 연도/배치까지 같은 이력이 부족하면 연도/배치를 뺀 같은 계열로 비교합니다(예: 2024 릴리스 이력으로 2026 릴리스 판단).
- 표본이 `min_samples`(기본 6) 미만이면 기준(역대 최저가)이 없어서 알림이 나가지 않습니다. 처음 며칠은 이력을 쌓는 기간이고,
  급하면 `config.yaml` 의 `seed_prices` 에 직접 도착가(원)를 적어 두면 그 값을 기준으로 바로 비교합니다.
- `price_caps` 로 목표가를 직접 정해 둔 상품(10/15/12CS/18/21년, 그린시슬 등 필요하면 추가)은 이력과 무관하게 그 가격 이하면 바로 알립니다.
- 같은 상품은 48시간 안에 다시 알리지 않고, 마지막 알림가보다 2% 이상 더 내려가면 간격과 무관하게 다시 알립니다. 품절 상품은 알리지 않습니다.
- 가격이 그대로인 동안 텔레그램 전송이 실패하면, 똑같은 가격으로는 자동 재시도되지 않습니다(더 이상 '새 기록'이 아니라서). 더 떨어지면 그때 알립니다.

## 설정 순서 (약 15분)

1. **텔레그램 봇**: 텔레그램에서 `@BotFather` → `/newbot` → 토큰 복사. 만든 봇에게 아무 메시지나 보낸 뒤
   `https://api.telegram.org/bot<토큰>/getUpdates` 를 열어 `"chat":{"id": ...}` 숫자를 확인합니다.
2. **GitHub 저장소**: 이 폴더를 새 저장소에 올립니다.
   비공개는 무료 실행 시간이 월 2,000분이라 30분 간격이 한계이고, 공개는 무제한입니다(공개해도 토큰은 Secrets 라 노출되지 않고, 공개되는 것은 가격 이력과 설정뿐).
3. **Secrets**: 저장소 Settings → Secrets and variables → Actions 에 `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 등록.
4. **점검 실행**: Actions 탭 → `setup-check` → Run workflow. 텔레그램 테스트 메시지가 오는지, 샵별로 상품이 몇 건 파싱되는지 로그를 봅니다.
   샵은 접속 IP 를 가려 받기도 해서 반드시 **GitHub 러너에서** 확인해야 합니다.
5. 파싱이 0건인 샵은 `config.yaml` 의 `listing_urls`(브랜드 목록 페이지)나 `selectors` 를 고치고 4번을 반복합니다.
6. 이후 `whisky-watch` 워크플로가 30분마다 자동 실행됩니다(수동 실행 시 dry_run 옵션 있음).

새 샵 후보를 찾을 때: Actions 탭 → `probe-shops` → Run workflow. 후보 샵들이 GitHub 러너에서 접속되는지, 어떤 플랫폼인지, 스프링뱅크 상품이 잡히는지 표로 보여 줍니다(`python -m whiskywatch probe`).

로컬에서 확인하려면:

```bash
pip install -r requirements.txt
python -m whiskywatch diagnose                 # 샵별 수집/파싱 점검
python -m whiskywatch run --dry-run            # 저장·발송 없이 알림 미리보기
TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python -m whiskywatch test-telegram
python -m pytest tests                         # 테스트
```

## 자주 바꾸는 설정 (`config.yaml`)

| 하고 싶은 것 | 위치 |
| --- | --- |
| 감시 제품 추가/삭제 | `watchlist` 에 키워드 한 줄 (모든 단어가 상품명에 있으면 대상, 검색어로도 사용) |
| 알림 민감도 | `alert.min_samples`(기준으로 삼을 최소 표본 수), `alert.baseline_days`(역대 최저가를 되돌아보는 기간) |
| 관세 0% (FTA 원산지증명서 확보 시) | `tax.tariff_rate: 0` |
| 실제 배송비 반영 | 샵별 `ship_base`, `ship_extra` |
| 카드 해외결제 수수료 반영 | `fx_card_markup_pct` |
| 2병 이상 주문 가정 | `assume_bottles` (소액면세 미적용, 배송비는 병당으로 나눔) |
| 샵 추가 | `shops` 에 항목 추가. Shopify 샵은 `type: shopify` + `products.json` URL 이 가장 안정적 |
| 봇 차단되는 샵 | 해당 샵에 `fetch: playwright` 시도 가능(requirements.txt 의 playwright 줄과 워크플로의 설치 단계도 같이 주석 해제 필요). 브라우저 실행 자체가 막히는 곳(PrestaShop 등)도 있어 만능은 아님 — Whisky Shop Italia·Passion for Whisky 는 이 방법도 안 돼서 목록에서 뺐습니다 |

## 알림 예시

```
Springbank 10 Year Old Local Barley 2026 Release 70cl [Local Barley]
The Whisky Exchange · 재고 있음 · 700ml

도착가(추정) ₩402,335
역대 최저가 기준(최근 4건) ₩507,500 이하 (기존 최저가 대비 -20.7%)

상품 GBP 99.96 -> ₩179,925 (VAT 20% 제외 가정)
배송(추정) GBP 30.00 -> ₩54,000
세금 ₩168,410 = 주세 ₩129,546 + 교육세 ₩38,864 (소액면세: 관세·부가세 면제)

https://...
```

## 알아 둘 한계

- **샵 사이트는 수시로 개편됩니다.** 파서, 세금 계산, 알림, 저장 로직은 100개 테스트를 통과했고, 각 샵의 실제 화면 구조를 확인해 설정했지만,
  실제 GitHub 러너에서의 수집은 4단계의 `setup-check` 로 반드시 확인하세요.
- **샵별 수집 방식**: TWE 는 robots.txt 가 검색 주소를 막아서 증류소 브랜드 목록 페이지(`listing_urls`)를 읽습니다. Whiskybase Shop 은 Lightspeed 브랜드 페이지,
  Shopify 기반 샵은 `type: shopify` 로, 세금·배송이 가격에 이미 포함된 샵은 `all_in: true` 로 추가할 수 있습니다(한글 상품명 자동 변환 지원, config.yaml 하단 예시 참고).
  TWE 는 GitHub 서버 IP 에서 403 으로 막힐 수 있습니다(setup-check 로 확인).
  Master of Malt 는 Vercel 보안 검사가 봇을 막아 기본 비활성(`enabled: false`)입니다.
  파서는 JSON-LD → 셀렉터 프리셋 → 범용 휴리스틱 순으로 시도하고, 한 샵이 실패해도 나머지는 계속 돌며, 연속 실패하면 텔레그램으로 알립니다.
- **수집하는 샵(19곳 중 활성 17곳)**: Whisky International Online, Hedonism Wines, Inn-Out Shop, Whisky Galore, Nickolls & Perks, Whiskybase Shop, Cadenhead's, Dunkeld Whisky Box, Whiskyfass, Rare Vintage Whisky, Rombo, Really Good Whisky Co, The Whisky Barrel, Whisky Paris, Whiskysite.nl, Hard To Find Whisky, Zeewijck.
  TWE·Master of Malt 는 서버 IP/봇 차단으로 꺼 둠. 전부 한국 배송 가능 여부와 배송비를 확인하세요(WIO 만 공식 요금표 값).
- **넣지 못한 샵(사유)**: whiskyshop.com·Lochfyne·The Whisky World·irishdrinkshop·Celtic Whiskey Shop·Royal Mile Whiskies(전부 접속 시 Cloudflare/봇 확인 화면), BBR·Robert Graham(목록이 자바스크립트로만 그려짐),
  Gauntleys·The Single Malt Shop(지금 스프링뱅크 계열 재고 없음), Must Have Malts·Vitatra(robots.txt 가 요청 간격을 각각 600초·180초로 요구), Jardin Vouvrillon(브랜드 필터 주소가 403으로 차단),
  Whisky Fix(상품명이 서버에서 '...'으로 잘려서 나와 숙성/에디션 구분이 어려움), Dekanta(일본 위스키 중심),
  Whisky Shop Italia·Passion for Whisky(둘 다 PrestaShop — GitHub 러너의 requests 요청에는 상품이 0건으로 나오고, `fetch: playwright` 로 바꿔도 브라우저 실행 자체가 실패해 진단이 죽는 문제가 계속돼 뺐습니다).
- **다중통화(Shopify Markets) 문제, 확인 후 수정함**: Shopify 샵(WIO·Hedonism·Inn-Out·Whisky Galore·Rombo·Really Good Whisky Co·The Whisky Barrel·Whisky Paris)은 접속 국가에 따라
  `products.json` 가격이 자동으로 그 나라 통화로 바뀝니다. 실제로 한국 IP 로 열어보니 Hedonism·Really Good Whisky Co·The Whisky Barrel·Rombo 에서 원화 숫자가 그대로 찍히는 걸 확인해서
  (예: 5만원대 상품이 "51134"로 찍힘), 모든 Shopify 샵 URL 에 `&currency=<샵 통화>` 를 붙여 항상 같은 통화로 고정했습니다. GitHub 러너가 어느 나라로 인식되든 이제는 영향받지 않습니다.
- **배송비, 실제 장바구니로 재확인함(2026-09)**: Really Good Whisky Co(1병 £46, 이후 2kg 구간마다 +£15 정도)·Hedonism(1병 £35 Express 기준)·The Whisky Barrel(1병 £25 Standard 기준)은
  실제 장바구니에 담고 한국 배송지로 배송비를 조회해 확인한 값으로 `ship_base`/`ship_extra` 를 고쳤습니다. 나머지 샵은 아직 실제 장바구니로 재확인 전이라 추정치일 수 있으니, 알림이 오면
  꼭 그 샵 장바구니에서 최종 배송비를 다시 확인하세요 — 일부 영국/유럽 샵은 DHL 등 특정 택배사를 쓰면 국제 배송비가 기본 £60~70대까지 올라가는 경우가 있습니다.
- **목표가(`price_caps`)**: config.yaml 에 스프링뱅크 10년 25만·15년 35만·12년CS 35만·18년 70만·21년 100만원(도착가 기준)을 지정해 두었습니다. 일반 제품(Local Barley·독립병입·100 Proof 등 제외)이 이 가격 이하가 되면 이력이 없어도 바로 알리고, 나머지 상품은 이력 중앙값 기준입니다.
- **독립병입(IB) 구분**: Signatory·Hunter Laing·Cadenhead's 등 독립병입사 병은 공식 병과 가격대가 달라서 기준가를 따로 냅니다(상품명에 병입사가 안 적히는 Cadenhead's 샵은 `add_tokens: [independent]`).
- **실시간이 아니라 준실시간**입니다. GitHub 예약 실행은 지연될 수 있고 기본 간격은 30분입니다. 한정 물량이 몇 분 만에 소진되는 상품에는 부족할 수 있습니다.
- **배송비는 추정치입니다(위 항목에서 재확인한 3곳 제외)**. 실제 배송비는 장바구니에서 한국 주소로 확인해 `ship_base`/`ship_extra` 를 고쳐야 정확합니다. 샵 간 비교와 소액면세 판정에 영향이 있습니다.
- **VAT 제외·관세 20% 는 가정**입니다. 샵이 수출 시 실제로 VAT/영국 주세를 어떻게 처리하는지는 첫 실제 구매 때 체크아웃 금액과 비교해 보정하세요.
- 봇 차단(Cloudflare 등)이 있으면 requests 로는 수집되지 않을 수 있습니다. `robots.txt` 가 허용하지 않는 경로는 기본적으로 요청하지 않으며(`respect_robots`), 요청 사이에 무작위 대기를 둡니다. 각 샵의 이용약관도 확인하세요.
- 통관 규정: 자가사용 인정은 1L 이하 1병 기준이며 재판매가 의심되면 통관이 보류될 수 있습니다. 세금 적용 시점은 주문일이 아니라 입항일(환율 포함)입니다.
- 경매 사이트(Whisky Auctioneer 등)는 낙찰가·마감시간 구조가 달라 이 프로그램의 범위에 포함하지 않았습니다.
- 60일 넘게 저장소 활동이 없으면 GitHub 이 (공개 저장소의) 예약 실행을 자동 중지합니다. 이력 커밋이 정기적으로 생기면 보통 문제없지만, 중지되면 Actions 탭에서 다시 켜면 됩니다.

## 구성

```
whiskywatch/
  monitor.py     수집 -> 도착가 -> 기준가 비교 -> 알림 -> 이력 저장 (한 사이클)
  parsers.py     JSON-LD / 셀렉터 프리셋 / 휴리스틱 / Shopify JSON 파서
  normalize.py   상품명 분석(증류소·숙성·에디션·용량), 비교 키 생성, 관심 제품 판별
  tax.py         한국 수입 세금 계산
  fx.py          환율 (캐시·폴백)
  store.py       이력(JSONL)·상태(JSON)·중앙값 기준가
  fetchers.py    requests / Playwright, robots.txt, 봇 차단 감지
  notify.py      텔레그램 / 콘솔
config.yaml      키워드, 샵, 임계값, 세율
data/            history/YYYY-MM.jsonl(월별 가격 이력), state.json (Actions 가 자동 커밋)
tests/           pytest (100개)
```
