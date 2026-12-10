# data/ — 데모용 작은 DB

`demo.sqlite`(약 16 MB)는 기존 제품 「영양제 관리 파트너」의 지식 DB `kb.sqlite`(약 260 MB)에서 이 비서가 쓰는 부분만 잘라 만든 것이다. 판정(약–영양제 주의, 복용 간격)은 `agent/engine/`의 기존 엔진이 이 DB만 읽고 한다. 원본 저장소 없이 실행된다.

## 표

| 표 | 행 수 | 내용 | 원 출처 |
|---|---|---|---|
| `drugs` | 42,694 | 허가 의약품 전체: 품목코드, 이름, ATC 코드, 허가 상태 | 식약처 의약품 제품 허가정보 (공공데이터포털 `MFDS_DRUG`) |
| `drug_ingredients` | 94,281 | 의약품별 성분 | 같음 |
| `cautions` | 616 | 영양제 성분 × 약 계열 주의(큐레이션 327행 중 해당분 + 데모 제품 라벨의 공식 주의 문구) | NIH ODS 성분 설명서, 식약처 건강기능식품 의약품 병용 섭취정보(`MFDS_HID_DRUG`), 제품 신고 라벨(`MFDS_I0030`), 의약품 허가 사용상의 주의사항(`MFDS_DRUG_LABEL`) 등. 행마다 `source` |
| `timing_rules` | 21 | 복용 간격·식사와 함께 규칙(예: 철분–레보티록신 4시간, 철분–시프로플록사신 6시간) | NIH ODS, MedlinePlus |
| `upper_limits` / `intake_reference` | 77 / 672 | 상한 섭취량, 권장·충분섭취량 | 2025 한국인 영양소 섭취기준(`KDRI2025`) |
| `unit_conversions` | 13 | IU·RAE·DFE 등 단위 환산 | KDRI 각주, NIH ODS |
| `ingredients` / `ingredient_aliases` / `ingredient_forms` | 80 / 112 / 43 | 성분 사전, 이름 변형, 성분 형태 | 식약처 건강기능식품 기능성 원료 정보(I0040·I0050·I2710) |
| `atc_names` / `drug_classes` / `user_medicine_classes` | 147 / 22 / 34 | ATC 코드 한글 이름, 라벨 문구→ATC 계열, 약 계열 선택지 | WHO ATC 지수 |
| `user_conditions` / `user_allergy_options` / `conditions` / `condition_evidence` | 17 / 14 / 15 / 142 | 질환·알레르기 선택지와 질환별 근거 | 식약처, 진료지침 등(행마다 `source`) |
| `source_materials` | 23 | 원재료명 → 성분 공급원 규칙 | 식약처 |
| `sources` | 139 | 위 모든 `source` ID의 제목·발행처·링크 | — |
| `products` 외 5개 | 13 | 데모 제품(아래)과 그 성분·형태·알레르기·속성 행: `products` 13, `product_ingredients` 64, `product_forms` 29, `product_allergens` 10, `product_attributes` 22, `product_unread` 0 | 식약처 식품안전나라 건강기능식품 품목제조신고(`MFDS_I0030`) |
| `demo_products` | 13 | 이 프로젝트가 추가한 표: 제품이 페르소나 영양제(`persona`)인지 대체 후보(`alternative`)인지 | — |
| `easy_drug` | 1,320 | e약은요 중 음주 관련 문장이 있는 약의 품목코드·이름·문장만(나머지 열은 비움) | 식약처 의약품개요정보(`MFDS_EASY`) |
| `build_info` | 12 | 원본 DB 빌드 기록 | — |
| `recalls`, `drug_dur`, `dur_rules` | 0 | 엔진이 조회하므로 구조만 두고 비움(회수, DUR 병용금기 등은 이 비서에 쓰지 않음) | — |

## 데모 제품 (`demo_products`)

페르소나의 영양제 4개(`persona`)와 칸마다 대체 후보 2~3개. 모두 국내 판매용 신고 제품이고 성분 행에 읽지 못한 항목이 없다.

| 칸 | 페르소나 제품 | report_no |
|---|---|---|
| 종합비타민 | 뉴라이프 뉴트리션 종합비타민16 | 200700170351428 |
| 오메가3 | GC녹십자웰빙 초임계 알티지 오메가3 (EPA+DHA 600 mg) | 200600200081475 |
| 칼슘+비타민 D | Calcium 600mg (탄산칼슘 600 mg + D 10 µg) | 200400200061000 |
| 철분 | 대원헬스 철분35 (철 35 mg + 비타민 C 30 mg) | 20172880193513 |

## 알아둘 점

- 약–영양제 판정은 `cautions`와 `timing_rules`에 있는 조합만 안다. 표에 없는 조합은 "확인된 주의 없음"이지 "안전"이 아니다.
- 종합비타민 제품 라벨에 "의약품 복용 시 전문가와 상담" 문구가 있어, 어떤 약을 넣어도 `kind=label_medicine`, `certainty=general` 안내가 하나 붙는다. 특정 약과의 충돌이 아니므로 침묵 판정에서는 무시한다.
- 재배포 조건 (2026-12-10 원문 확인):
  - 식약처 의약품 제품 허가정보(data.go.kr/data/15095677), e약은요(15075057), 건강기능식품 품목제조 신고사항(15058865)·원재료(15061756): 공공데이터포털 표시 "이용허락범위 제한 없음".
  - 식약처 저작권정책: 「저작권법」 제24조의2에 따라 허락 없이 이용 가능, 제37조에 따라 **출처 명시 필요**.
  - 출처 표기: "식품의약품안전처, 공공데이터포털(data.go.kr) — 의약품 제품 허가정보, 의약품개요정보(e약은요), 건강기능식품 품목제조신고". 
  - NIH ODS·KDRI 2025·MedlinePlus 등은 수치·권고 몇 줄만 출처(`sources` 표)와 함께 인용한다. 원문 정책 페이지는 접근이 막혀(NIH 403) 직접 확인 못 함 — 알려진 한계.

## 다시 만들기

원본 `kb.sqlite`는 저장소에 없다(기존 프로젝트 `2026-10_supplements-info`에서 `python -m supplement_checker.kb.build`로 만든다).

```
uv run python scripts/build_demo_db.py <기존 프로젝트>/data/kb.sqlite
uv run pytest
uv run python scripts/compare_with_full_kb.py <기존 프로젝트>   # 원본 전체 DB와 같은 결과인지 확인
```

같은 원본이면 `demo.sqlite`는 바이트 단위로 같게 만들어진다.

## 갱신 기록

- 2026-12-10: 원본 `kb.sqlite`를 파트너 저장소 main `a7692e0`(결정 #237) 기준으로 다시 잘라 만듦. 약–영양제 주의(`cautions`) 525 → 616행, 새 출처 `MFDS_DRUG_LABEL`(식약처 전문의약품 허가 '사용상의 주의사항') 91행. 데모 약에서는 레보티록신↔비오틴·요오드(갑상선 검사 간섭, 안내 등급)가 새로 잡힌다.
