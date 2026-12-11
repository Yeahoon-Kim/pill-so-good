# replay fixtures/scenario_confirm.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| CA | CA1 | propose | propose | PASS | review_supplement, confirm_item, review_supplement, add_supplement, notify, conclude | 58961/1198 | '에브리타임'은 여러 제품 중 사용자가 홍삼정에브리타임마일드를 골랐고, 겹치는 성분·상한 초과·약과의 확인된 주의가 없어 07:30 아침 식사 후 복용을 제안하고 알렸다. |
| CA | CA1-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CA | CA1-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CN | CN1 | silent | silent | PASS | review_supplement, confirm_item, conclude | 32912/301 | 목록에서 확인하지 못한 제품이라 판단하지 않음(사용자가 '목록에 없음'을 선택). |
| CN | CN1-none | {"confirm_item": "reject"} | {"confirm_item": "reject"} | PASS | - | 0/0 |  |
| CN | CN2 | silent | silent | PASS | review_supplement, conclude | 20961/221 | 'Zyntrax Velmora'를 식약처 건강기능식품 신고 목록에서 찾지 못해 판단을 보류합니다. 상자 뒷면의 제품명·제조사·신고번호를 알려주시면 다시 확인하겠습니다. |
| CD | CD1 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, update_schedule, notify, conclude | 64990/2695 | 씬지로이드(레보티록신) 처방을 06:30으로 기록하고, 철분·칼슘·종합비타민 시각을 간격 규칙에 맞춰 옮기는 수정안을 제안·안내했다. 쉬기 대상은 없다(시간 조정으로 해결 가능, 칼슘 간격은 약사 확인). |
| CD | CD1-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CD | CD1-ok | {"update_schedule": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CD | CD2 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, pause_supplement, notify, conclude | 62427/2550 | 쿠파린정(와파린) 7일분 처방이 기록됐고, 오메가3와 항응고 작용이 겹쳐 시간 조정으로는 해결되지 않아 상담 전까지 쉬기를 제안했다. 종합비타민·철분은 안내 수준이라 알림에 함께 적었고, 처방 함량(3mg)과 확인된 제품(5mg)이 달라 약사 확인을  |
| CD | CD2-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CD | CD2-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 37518/1415 | 쿠파린(와파린) 7일분 처방을 저녁 식후 19:30으로 기록했고, 오메가3(EPA·DHA)는 출혈 위험 때문에 상담 전까지 쉬기를 제안·알림 발송했다. 종합비타민·철분의 비타민C·E는 참고 안내로만 알렸다. |
| CP | CP1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP2 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 36859/1391 | 홍삼정 에브리타임 마일드는 쿠파린(와파린)과 출혈 위험 관련 주의가 있어 시간 조정이 아닌 상담 대상이므로, 처방 끝(2026-12-15)까지 쉬는 상태로 추가하고 약사 질문지를 보냈다 [MFDS_HID_DRUG][MFDS_I0030]. |
| CP | CP2-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP3 | propose | propose | PASS | review_supplement, confirm_item, review_supplement, add_supplement, notify, conclude | 60187/1583 | 에브리타임로얄(홍삼)은 복용 중인 쿠파린(와파린)과 시간 조정으로 해결되지 않아, 상담 전까지 쉬는 상태(07:30 자리)로 추가하고 약사 질문지와 함께 알렸습니다. |
| CP | CP3-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CP | CP3-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CW | CW1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 38108/2004 | 쿠파린(와파린) 처방 19:30 기록 완료. 오메가3는 와파린과 함께 먹으면 출혈 위험을 높일 수 있어 시간 조정으로 해결되지 않으므로 상담 전까지 쉬기를 제안하고 약사 질문지를 보냈다 [MFDS_HID_DRUG][ODS_OMEGA3]. |
| CW | CW1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CW | CW2 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, pause_supplement, notify, conclude | 63067/2017 | 사용자가 5mg이 아니라고 해서 같은 이름의 쿠파린정2mg(하나제약)을 골라 새 처방(12/09~12/15, 저녁 식후 19:30)을 기록했다. 와파린과 오메가3의 출혈 위험 상호작용은 시간 조정으로 해결되지 않아 상담 전까지 오메가3를 쉬도록 제안하 |
| CW | CW2-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CW | CW2-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
