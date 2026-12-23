# Chi phí giám sát (OBS-01, AC-14)

Ngưỡng: p95 tăng ≤ 5%, RPS giảm ≤ 5%, CPU API tăng ≤ 5 điểm %. Off = APP_METRICS_ENABLED=false, không ai hỏi số đo; on = bật số đo, runner hỏi /actuator/prometheus mỗi 5 s.

| Cặp | p95 off (ms) | p95 on (ms) | p95 tăng | RPS off | RPS on | RPS giảm | CPU API off | CPU API on | CPU tăng (điểm) | Đạt |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| obs #1 | 120 | 120 | 0.0% | 95.7 | 95.0 | 0.7% | 173.7 | 180.6 | 6.9 | không |
| obs #2 | 120 | 120 | 0.0% | 95.4 | 94.8 | 0.6% | 175.7 | 183.2 | 7.5 | không |

Kết luận: **KHÔNG ĐẠT**. Hai cặp lệch nhau nhiều hơn hiệu ứng cần đo thì kết quả là "không phân biệt được", ghi vào ADR (constitution V.4).
