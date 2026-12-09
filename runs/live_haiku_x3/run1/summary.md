# replay fixtures/scenario_step1.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| main | S1 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, draft_schedule, update_schedule, notify, conclude | 36515/2752 | 씬지로이드(레보티록신) 06:30 아침 복용과 철분35(07:30)·Calcium 600mg(07:30)의 간격이 부족(60분). 두 건 모두 시간 간격으로 해결 가능(resolution=spacing)이라 시간표 수정안 제안. 칼슘 4시간은 공식 수 |
| main | S2 | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| main | S4 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, pause_supplement, notify, conclude | 28123/2733 | 와파린(B01AA03)과 오메가3(EPA·DHA) 충돌은 resolution=consult, level=warn이라 시간 조정으로 해결되지 않음. 오메가3 쉬기를 제안하고 약사 질문지를 보냈다. 비타민 E·C는 note 안내로만 포함. 시간표 변경은  |
| main | S5 | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| main | S6 | silent | silent | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, conclude | 23641/1147 | 타이레놀정500mg(아세트아미노펜, 202106092)을 처방으로 기록했다(아침·점심·저녁 식후, 12/15~12/17, 3일분). 기존 엔진 점검에서 이 약과 직접 관련된 주의가 없었고(has_specific=false), 지금 먹는 영양제와의 충돌 |
| main | S7 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(씬지로이드, H03AA01): 같은 영양제 구성으로 이미 점검·처리함(checked:propose, notify:approved, schedule:approved; 첫 처리 이벤트 S1). 시간표 유지, 새 알림 없음. |
| P1 | P1 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, draft_schedule, update_schedule, conclude | 35328/1857 | 씬지로이드정(레보티록신)과 철분·칼슘이 겹침(ODS_FE, ODS_SCOOP2011). 두 항목 모두 시간 간격으로 해결 가능(resolution=spacing)이라 notify_level=warning_only 규칙에 따라 알림 없이 시간표 수정안만 |
| P1 | P1-ok | {"update_schedule": "approve"} | {"update_schedule": "approve"} | PASS | - | 0/0 |  |
