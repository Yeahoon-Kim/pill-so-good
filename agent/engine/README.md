# agent/engine — 기존 엔진 반입분

기존 프로젝트 「영양제 관리 파트너」(`2026-10_supplements-info`, 같은 저자, MIT)의 판정 엔진 중 이 비서가 쓰는 부분. 원본 저장소 없이 `data/demo.sqlite`만으로 동작한다. 원본 커밋 `f2c8a5d8a5981bea3280004e9f15dca264f54a65`. 2026-12-12에 `intake.py`·`alerts.py`만 원본 main `7498067bc71409d480a20183e994497384059653`(결정 #238·#239, 기능 커밋 b37baf4, 병합 c0bce98)에서 다시 복사했다. 두 커밋 사이에 엔진에서 바뀐 파일은 이 둘뿐이라 나머지는 f2c8a5d 그대로다(파일 맨 위 `Commit:` 주석이 파일별 출처). 라이선스 원문은 `LICENSE.supplement-partner`.

## 그대로 복사한 것 (코드 수정 없음, 파일 맨 위에 출처 주석만 추가)

| 파일 | 하는 일 |
|---|---|
| `alerts.py` | 약–영양제 주의(`cautions`), 복용 간격 안내(`timing_rules`), 라벨 경고, 질환 안내, 약 자체 안전 사용 규칙. 출처(`source`)를 항목마다 붙인다. 7498067부터 `functional_limit_notes()`: 한국 상한이 없는 기능성 성분이 외국 공식 평가 양에 닿으면 note(`functional_limits` 표: 모나콜린 K 하루 3 mg, EPA+DHA 하루 5 g) |
| `intake.py` | 제품 성분 합산, 중복, 상한·권장량 비교. 7498067부터 상한 초과 항목에 `over_effect={text, source}`와 안내 한 줄(`overdose_effects` 표, MedlinePlus·EFSA) |
| `routine.py` | 제품별 복용 시각 제안과 간격 규칙 위반 검사(약 시간은 고정, 영양제를 옮김) |
| `checker.py` | `check()`: intake + alerts를 한 번에 |
| `profile.py` | 사람 정보(`Profile`: 나이, 성별, 복용 약 품목코드 등) |
| `memo.py` | 한 요청 안의 조회 재사용 |
| `__init__.py` | 패키지 설명 |

원본 대비 결과 동일 확인: 같은 4개 약(씬지로이드, 쿠파린, 씨프로, 타이레놀) × 페르소나 영양제 4개에 대해 `check()`, `routine()`, 약 이름 검색 결과가 전체 `kb.sqlite`와 같다. 과량 추가분을 지나는 3개 사례(철분 2회분 상한 초과, 홍국 모나콜린 K 4 mg, EPA+DHA 5 g 이상)도 같다(`scripts/compare_with_full_kb.py`).

## 이 프로젝트에서 새로 만든 것

| 파일 | 내용 |
|---|---|
| `drugs.py` | `connect()`(읽기 전용 연결), `find_drug(db, 이름)`(허가 의약품 후보·ATC·성분). 검색 SQL은 원본 앱의 `/api/drugs`와 같다 |
| `../../scripts/build_demo_db.py` | 원본 `kb.sqlite`에서 `data/demo.sqlite`를 재현 가능하게 만드는 스크립트 |
| `../../scripts/compare_with_full_kb.py` | 원본 전체 DB와 결과를 비교하는 스크립트 |
| `../../tests/test_demo_data.py` | 설계 시나리오(S1·S4·S6·S10)와 출처 검증 |

## 가져오지 않은 것

제품 검색(`search.py`), 추천·순위(`suggest.py`, `rank.py`), 개선점(`improve.py`), 안내문(`guide.py`), 웹 서버·안드로이드 앱, DB 빌드 코드(`kb/`), 회수·DUR 데이터.
