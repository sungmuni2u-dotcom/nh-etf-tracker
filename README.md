# 퇴직연금 ETF 자금흐름 추적

농협 DC형 퇴직연금에서 살 수 있는 ETF(위험등급 1·2등급)를 대상으로,
**돈이 들어오는 테마를 한발 먼저 찾고 진입 타이밍을 알려주는** 대시보드입니다.
조회·분석만 하며 매수·매도 기능은 없습니다.

- 대시보드: `https://<GitHub 아이디>.github.io/nh-etf-tracker/`
- 갱신: 국내 분석 평일 18:37 · 글로벌 지표·뉴스 매시간(매시 17분), 한국 시간
- 수동 갱신: Actions → "데이터 갱신 · 대시보드 배포" → Run workflow (global / kr / all)
- 알림: 텔레그램 (핵심 진입 신호, 테마 상태 변화, 과열 진입, 목록 변경, 갱신 실패)

## 매일 볼 곳: 홈 화면 "오늘의 결론" 3칸

| ① 오늘의 국면 | ② 새로 떠오르는 테마 | ③ 진입 신호 ETF |
|---|---|---|
| 공격 / 중립 / 방어 | 유입 초기·확인 테마, 미국 선행 여부 | 테마 조건 + 진입 조건을 함께 충족한 농협 ETF |

## 판단 기준 (config/settings.yaml 에서 변경)

**시장 국면**: 환율 20일 변화, 미국 10년 금리 20일 변화, VIX, S&P500·KODEX200 60일선, 외국인 20일 순매수를 각각 +1/0/−1로 더해 판정합니다.

**테마 자금유입**: ETF 구성종목(국내) 또는 ETF 자체(해외 전용 테마)로 계산합니다.
- 거래대금 지속 증가 40%: 20일/60일 평균 1.1배 이상 + 주간 거래대금이 12주 평균을 2주 이상 연속 상회
- 외국인·기관 20일 누적 순매수 30% (국내 테마만)
- 4주 초과수익 20%: KODEX 200(국내) / TIGER 미국S&P500(해외) 대비
- 종목 확산 10%: 구성종목 중 20일선 위 비율 60% 이상
- 4개 중 3개 이상 통과하면 **유입 초기**, 10거래일 이상 이어지면 **유입 확인**. 하루 급등 뒤 거래대금이 이어지지 않으면 **이벤트성**.

**진입 신호**
- 필수: **120일 이격도 ≤ 110** (넘으면 과열·진입 금지), **MACD 0선 위**
- 핵심 ★: 0선 위에서 눌림(MACD < 시그널) 후 **MACD선이 시그널선을 상향 돌파**
- 보조: 20·60일선 위, RSI 50~65, 거래대금 최근 5일 평균 > 최근 10일 또는 20일 평균
- 과거 데이터로 핵심 신호 뒤 5·10·20일 수익률을 검증해 "진입 신호" 화면에 보여줍니다.

## 처음 설정 (한 번만)

1. **Secrets 등록**: 저장소 Settings → Secrets and variables → Actions → New repository secret
   - `KRX_ID`, `KRX_PW`: [KRX 정보데이터시스템](https://data.krx.co.kr) 회원 아이디·비밀번호 (2026-02-27부터 로그인 필수)
   - `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`: 텔레그램 알림용 (없으면 알림만 생략)
2. **Pages 켜기**: Settings → Pages → Source 를 **GitHub Actions** 로 선택
3. **첫 실행**: Actions 탭 → "데이터 갱신 · 대시보드 배포" → Run workflow → mode `all`
   - 첫 실행은 과거 데이터를 모으느라 20~40분 걸립니다. 이후에는 몇 분이면 끝납니다.

### 텔레그램 봇 만들기
1. 텔레그램에서 @BotFather → `/newbot` → 받은 토큰을 `TELEGRAM_TOKEN` 에 저장
2. 만든 봇에게 아무 메시지나 보낸 뒤, 브라우저에서 `https://api.telegram.org/bot<토큰>/getUpdates` 를 열어 `chat":{"id":` 뒤 숫자를 `TELEGRAM_CHAT_ID` 에 저장

## 농협 매매가능 목록 업데이트
농협에서 받은 엑셀을 **uploads 폴더에 올리면**(GitHub 웹에서 Add file → Upload files) 자동으로 다시 분류하고,
추가·삭제된 ETF를 텔레그램으로 알립니다. 파일 이름에 날짜(예: `퇴직연금ETF_2026.07.31.xlsx`)를 넣어 주세요.
마지막 업데이트 후 90일이 지나면 화면에 갱신 안내가 나옵니다.

## 주요 일정
`config/calendar.yaml` 에 직접 적습니다 (FOMC, CPI, 수출입 동향, 실적 발표 등).

## 데이터 출처와 한계
- KRX(pykrx): ETF 시세, 구성종목, 전 종목 시세, 외국인·기관 순매수 — 장 마감 후 확정 데이터
- Yahoo Finance: 미국 지수·테마 ETF, 환율, 금, 원유, VIX — 비공식이므로 FRED(공식)와 교차 확인
- FRED: 미국 10년 금리, 원/달러, WTI, VIX — 하루~며칠 늦게 반영
- Google 뉴스 RSS: 뉴스·인물 발언 **제목과 링크만** (해석 없음)
- 실시간이 아닌 하루 단위 갱신입니다.
- 투자 참고용이며 투자 권유가 아닙니다. 과거 검증 결과가 미래 수익을 보장하지 않습니다.

## 구조
```
config/      settings.yaml(판단 기준) · markets.yaml(글로벌·뉴스 대상) · calendar.yaml(일정)
data/        universe.csv(농협 목록) · cache/(시세 누적) · history/(분석 결과)
tracker/     krx · themes · indicators · globalmkt · news · regime · notify · run · build_site
site/        대시보드 화면 (site/data/latest.json 을 읽음)
scripts/     농협 엑셀 → 목록 변환
tests/       합성 데이터로 판정 규칙 확인 (python -m pytest)
```
