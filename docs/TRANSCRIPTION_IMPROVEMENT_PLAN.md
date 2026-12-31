# Kế hoạch cải tiến phiên âm (v2.17, cập nhật v2.17.2)

Bằng chứng: [audit](TRANSCRIPTION_AUDIT.md). Cách đo: [benchmark](TRANSCRIPTION_BENCHMARK.md).

## Đã có, cải tiến và xây mới

| Hạng mục | Trước v2.17 | Trong v2.17 | Còn lại |
|---|---|---|---|
| P0 Toàn vẹn | chạy tiếp khi đứt, báo khoảng trống trên 60 giây | sửa mất dữ liệu; tìm đoạn bị ẩn, khoảng trống, đầu và cuối tệp | đo tỷ lệ cảnh báo đúng |
| P0 Độ tin cậy | không có | lưu số đo, đánh cờ, lọc chỗ cần kiểm tra | hiệu chỉnh ngưỡng logprob trên bài mới |
| P0 Nghe và sửa | nghe từ mốc giờ | nghe đúng đoạn, sửa, xác nhận, hoàn tác | — |
| P0 Phiên âm lại một đoạn | chỉ có `--force` cho cả bài | 8 cấu hình, xem cạnh nhau, người dùng chọn | đo `cua_so`, `cua_so_lech` |
| Đo chất lượng | `bench.py`, ký tự/phút | `asr_eval.py`, có bản chép tay | cần người chép tay |
| P1 Từ điển | `data/glossary/<môn>.txt`, sửa sau phiên âm, gợi ý | chưa đổi | xem dưới |
| P2 Tách người nói | không có | chưa làm | đánh giá trước |
| P2 Phân loại nội dung | `assignments.py` nhận bài tập, hạn, thi bằng luật | chưa đổi | xem dưới |

## v2.17.1: đã sửa (27/12/2026)

| Mức | Lỗi | Nguyên nhân gốc |
|---|---|---|
| P0 | Sai dấu vẫn được chấm là đúng | `words()` chỉ lấy chữ số; `quantities.py` cũng bỏ dấu. Số mũ `⁻³` mất dấu trừ vì `⁻` không phải chữ hay số |
| P0 | Bản sửa trống làm đoạn có lời biến mất | `review.save` nhận `rows=[]` cho mọi đoạn; chỉ giao diện chặn ô trống. Đoạn đã "sửa" cũng bị loại khỏi danh sách cần kiểm tra |
| P1 | Ca `terms` để trống bị tính là im lặng | `score` xét bản chép trống thay vì xét loại ca; một ca hỏng làm dừng cả lượt đo |
| P1 | Trung vị sai khi số mẫu chẵn | lấy phần tử thứ `len // 2` |
| P1 | Mất điện giữa một chữ Nga khoá cả bài và việc cập nhật chỉ mục | bản sửa T1 của v2.17 chỉ bắt lỗi JSON, chưa bắt lỗi giải mã UTF-8 |

## Phát hiện khi rà soát, chưa sửa

Mỗi mục đã được tái hiện bằng dữ liệu tổng hợp, trừ mục ghi khác.

| Mức | Phát hiện | Đề xuất |
|---|---|---|
| P1 | **Hỏi đáp, thẻ ôn tập và bản dịch chưa so dấu.** Câu trả lời `M = -25` với nguồn ghi `25` vẫn là SUPPORTED. Ở hỏi đáp, đây là luật cố ý giữ từ v2.16 để chỉ số faithfulness còn so được | dùng `Quantity.negative`, hạ xuống PARTIALLY_SUPPORTED, ghi phiên bản định nghĩa. **Cần bạn duyệt** |
| P2 | Hai tiến trình cùng phiên âm một bài thì đoạn bị ghi đôi (8 dòng cho 4 đoạn). Nút trên web và `phien_am.bat` không dùng khoá `.auto.lock` | khoá theo từng bài trong `lecture_tool.process` |
| P2 | `.meta.json` (khi `process`, `boards.py` ghi thêm giờ) và `.summary.json` không ghi qua tệp tạm. Tệp cụt làm bài kẹt cho tới khi xoá tay hoặc chạy `--force` | dùng `integrity.write_json` |
| P2 | Sau `--force`, bản sửa cũ thôi áp dụng mà trang không báo | hiện "n bản sửa không còn khớp" kèm nội dung cũ |
| P2 | Sau khi sửa lời giảng: cảnh báo số liệu của thẻ dùng kết quả cũ tới khi mở lại ứng dụng; nhiệm vụ quét lại nằm cạnh nhiệm vụ cũ; tóm tắt không làm lại; web không báo chỉ mục đã cũ | thêm `review.signature` vào khoá của `study.checks`; so chữ ký bài với `manifest.json` để báo |
| P2 | `by_cat` gồm cả ca mà một số cấu hình không chạy, nên không so được. Dừng giữa chừng thì mất hết kết quả đo | dùng cùng tập ca với phần tổng; ghi dần từng ca |
| P2 | Lọc nhấn cao tần cần thêm khoảng 3 lần dung lượng âm thanh. Bài 3 giờ: ước tính 0,66 GB + 2,0 GB, tính từ phép đo 10 phút | lọc theo từng khối, có kiểm thử kết quả giống hệt bản hiện tại |
| P3 | Ma trận CER lớn theo bình phương độ dài: ca 38 phút khoảng 0,4 GB, 60 phút khoảng 2,4 GB (ước tính) | chỉ giữ hai hàng, vì CER chỉ cần tổng số lỗi |
| P3 | `--repeat n` đếm mỗi ca n lần ở `cases`; tên tab trình duyệt còn ghi 2.16.0-dev; ba tệp có kiểu xuống dòng khác bản commit (`app/study.py`, `app/transcript.py`, `docs/ARCHITECTURE.md`) nên diff bị nhiễu | sửa khi chuẩn bị PR; xem diff bằng `--ignore-cr-at-eol` |

Bản phiên âm thật (27 bài, 2005 đoạn): 0 dòng hỏng, 0 mốc giờ sai, 0 đoạn trùng mốc, 8 cặp đoạn liền nhau giống hệt chữ (có thể do Whisper lặp). Chưa có bản sửa nào được lưu.

## v2.17.2: bỏ một câu máy bịa (duyệt và làm 27/12/2026)

Lưu ô trống cho đoạn có lời vẫn bị từ chối. Bỏ có chủ đích là thao tác riêng:

1. Nút "Đoạn này không có lời", tách khỏi nút lưu. Bước xác nhận hiện lại chữ sẽ bị bỏ, con trỏ đặt ở "Không bỏ".
2. Yêu cầu gửi kèm mã băm của chữ đang hiện (`seen`). Chữ đã đổi thì từ chối.
3. Lưu thành loại bản sửa `removed`. Bản máy và lịch sử giữ nguyên, hoàn tác được. Phiên âm lại ra chữ khác thì chữ mới hiện lại.
4. Dòng đó vẫn hiện, gạch ngang, ghi "Bạn đã bỏ, không có lời này". Chỉ mục bỏ qua sau khi cập nhật.

Giới hạn: bỏ cả đoạn, không bỏ được một phần; muốn giữ phần có thật thì sửa chữ trong ô. Tóm tắt, thẻ và nhiệm vụ đã tạo từ câu bịa không tự làm lại (xem mục P2 về dữ liệu cũ).

## Đề xuất v2.17.3, chờ duyệt

1. So dấu trong hỏi đáp và thẻ ôn tập (P1, cần duyệt).
2. Ghi tệp an toàn và khoá theo bài (P2, dữ liệu gốc).
3. Báo khi chỉ mục, thẻ hoặc bản sửa đã cũ (P2).
4. Công bằng `by_cat`, ghi dần kết quả đo (P2). Nên xong trước khi chép tay 30 đoạn.

## Thứ tự tiếp theo

1. **Tìm cấu hình không làm rơi câu.** Đã chạy GPU: 4 cấu hình trọn bài đều chỉ giữ được một trong bốn câu đã xác nhận. Khối 15 giây còn tệ hơn. Cắt đều không VAD (`cua_so`) giữ được 3/4 nhưng phụ thuộc điểm cắt. Kiểm lại trên bốn bài giảng khác.
   Phương án đánh dấu chỗ hai lượt không khớp chưa khả thi với các cấu hình đã đo: hơn nửa số cửa sổ 30 giây đều khác nhau nhiều, nên không chỉ ra được chỗ mất.
2. **Chép tay ít nhất 30 đoạn** đủ mười loại.
3. **Quyết định VAD và mốc giờ** theo số đo. Chỉ đổi mặc định khi đạt điều kiện trong benchmark.
4. **P1 Từ điển.** Mở rộng `glossary`, không tạo hệ thống thứ hai:
   - cho phép tên 3–4 chữ, nhưng chỉ **gợi ý**, không tự sửa;
   - bật/tắt từng nhóm theo môn, chỉnh trên web;
   - mỗi lần sửa phải kèm số đo gần giống và nút hoàn tác;
   - thử `hotwords` của Whisper như một cấu hình đo. Dự án từng tắt câu gợi ý vì Whisper chép lại nó.
5. **P2 Tách người nói.** Chưa chọn model. Cần đánh giá VRAM khi chạy tuần tự, giấy phép, dependency và kết nối mạng trước khi xin duyệt.
6. **P2 Phân loại nội dung.** Dùng luật có sẵn cho bài tập, hạn, thi; Qwen cục bộ cho phần còn lại. Nhãn ở tệp riêng, luôn kèm mốc giờ và có "chưa chắc". Không xoá nội dung ngoài lề.

## Dữ liệu mới và cách quay lui

| Tệp cạnh bản phiên âm | Nội dung | Xoá đi thì |
|---|---|---|
| `<bài>.levels.json` | mức âm thanh theo giây | đo lại bằng `integrity.py` |
| `<bài>.review.json` | bản sửa và lịch sử sửa | về bản máy, **mất công sửa tay** |
| `<bài>.retry.json` | kết quả phiên âm lại | chỉ mất phần so sánh |

- `.segments.jsonl` không bị sửa sau khi phiên âm xong. Ba trường độ tin cậy là phần thêm.
- Sao lưu `*.review.json` cùng `data/`.
- Quay lui v2.17.2: chép `app/` và `tests/` trong `_archive/v2.17.2_truoc_khi_sua/` về chỗ cũ. Câu đã bỏ sẽ hiện lại, không mất gì.
- Quay lui v2.17.1: chép `app/` và `tests/` trong `_archive/v2.17.1_truoc_khi_sua/` về chỗ cũ, xoá `tests/test_reliability.py`. Định dạng dữ liệu không đổi nên không cần chuyển đổi. Lưu ý: bản v2.17.0 lại chấp nhận bản sửa trống.
- Quay lui v2.17: chép các tệp trong `_archive/v2.17_truoc_khi_sua/` về chỗ cũ, xoá bốn tệp mới trong `app/` (`integrity.py`, `review.py`, `retranscribe.py`, `asr_eval.py`), `do_phien_am.bat` và `tests/test_transcription_integrity.py`. Dữ liệu vẫn đọc được bằng bản cũ, nhưng bản sửa tay sẽ không được áp dụng.

## Đánh giá bảo mật

- Không thêm dependency, model, cổng mạng hay telemetry. Whisper chỉ nạp model có sẵn (`local_files_only`).
- Hai API mới (`/api/transcript/review`, `/api/transcript/retry`) dùng chung chốt phiên, Origin và Host. Mã bài phải khớp danh sách quét được; mốc sửa phải khớp một đoạn có thật.
- Lệnh nhả VRAM đi qua `offline.request`, chỉ tới `127.0.0.1:11434`.
- LLM không được cấp thêm quyền nào.

## Rủi ro đã biết

- Bấm "Cập nhật chỉ mục" sau khi sửa thì hỏi đáp mới dùng bản mới. Tóm tắt đã tạo không tự làm lại.
- Phiên âm lại dùng đoạn cắt riêng, nên ranh giới khối khác lần đầu. Dòng "Cấu hình hiện tại" có thể khác bản gốc.
- Bài chưa đo âm lượng sẽ hiện mọi khoảng trống từ 10 giây, kể cả im lặng thật.
