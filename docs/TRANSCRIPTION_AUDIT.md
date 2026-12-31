# Audit chất lượng phiên âm (v2.17)

Ngày đo: 25/12/2026. Mốc mã: `9e0670e` cộng các thay đổi v2.16 chưa commit.

Tài liệu này không chứa tên bài, tên người hay lời giảng.

## Kết luận chính

1. **Đã xác minh, đã sửa:** máy tắt giữa lúc ghi rồi chạy tiếp thì mọi đoạn sau dòng dở bị mất, mà bài vẫn được đánh dấu xong.
2. **Đã xác minh, nay được hiển thị:** 35 đoạn (884 giây) trong 26 bài bị ẩn mà không báo. Bộ lọc nhận ra có tiếng, Whisper trả về câu rác, rồi `clean_segments` bỏ cả đoạn.
3. **Đã xác minh về cơ chế, chưa biết mất bao nhiêu lời:** khoảng một nửa thời lượng (≥ 14,35 trên 28,57 giờ) không được đưa vào Whisper vì bộ lọc lời nói (VAD) cắt bỏ. Phần này gồm cả im lặng thật.
4. **Chưa đo được:** WER, CER và mọi chỉ số cần bản chép tay. Chưa có đoạn nào được người kiểm tra.

## Phạm vi và cách đo

- Đọc toàn bộ `app/lecture_tool.py`, `bench.py`, `transcript.py`, `watch.py`, `terms.py` và phần liên quan của `rag.py`, `app.py`, `assignments.py`.
- Phân tích 27 bản phiên âm có sẵn, chỉ đọc. Các số tổng tính trên 26 bài, vì hai bài có âm thanh giống hệt nhau (cùng MD5).
- Âm thanh giải mã ngay trên máy người dùng, không gửi ra ngoài.
- Không chạy được Whisper trong đợt này: môi trường làm việc không có GPU và không có `faster-whisper`.
- Hành vi thư viện lấy từ mã nguồn công khai [faster-whisper v1.2.1](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py), đúng phiên bản trong `requirements-lock.txt`. Chưa đối chiếu với bản đã cài trong runtime.

## Cấu hình đang chạy

| Mục | Giá trị | Nơi đặt |
|---|---|---|
| Model | large-v3 | `app.job_lectures`, `lecture_tool.main` |
| Kiểu tính | float16 trên GPU, int8 trên CPU | `pick_device` |
| Chế độ | theo lô, batch 8 | `transcribe` |
| Beam | 5 trên GPU, 2 trên CPU | `transcribe` |
| VAD | ngưỡng 0,25; im lặng tối thiểu 1500 ms; đệm 600 ms | `lecture_tool.VAD` |
| Độ dài khối | tối đa 30 giây **lời nói**, không gối nhau | thư viện (`collect_chunks`) |
| Tiền xử lý | nhấn cao tần 0,95 và chuẩn hoá mức | `preemphasis` |
| Mốc giờ từng từ | tắt | mặc định thư viện |
| Ngưỡng no-speech, logprob | đặt `None` | `transcribe` |
| Compression ratio, thử lại ở nhiệt độ cao hơn | **không có tác dụng** ở chế độ theo lô | thư viện |
| Lọc ảo giác | danh sách câu quen thuộc, lặp từ lần thứ 3, chép lại câu gợi ý | `clean_segments` |

## Phát hiện

### T1. Mất dữ liệu khi chạy tiếp sau sự cố · Cao · Đã sửa

- **Bằng chứng:** `read_jsonl` gặp dòng hỏng thì `break`; `transcribe` ghi nối vào đúng dòng dở. Tái hiện với 4 đoạn: đọc lại chỉ còn 1, bài đã được đánh dấu xong.
- **Ảnh hưởng thực tế:** 27 bài hiện có không bài nào có dòng hỏng.
- **Sửa:** `close_last_line` tách dòng dở; `read_jsonl` bỏ đúng dòng hỏng; `.meta.json` ghi qua tệp tạm.
- **Chi phí:** không đáng kể. **Kiểm thử:** `Resume.test_cut_line_loses_nothing`.

### T2. Đoạn bị ẩn không báo · Cao · Đã hiển thị

- **Bằng chứng:** `clean_segments` bỏ cả đoạn khi khớp `HALLUCINATION_RE`. Có 35 đoạn, 884 giây. Riêng bản ghi 38 phút: 8/62 đoạn, 277 giây (12% thời lượng).
- **Nguyên nhân:** VAD chuyển âm thanh sang Whisper, Whisper chỉ trả về câu ảo giác. Các đoạn đã kiểm đều là câu rác thuần, chưa thấy lời thật bị xoá kèm.
- **Câu rác lẫn trong lời thật:** đã gặp khi chạy GPU ngày 25/12: beam 10 ra khoảng 25 giây lời rồi thêm một câu rác, và bộ lọc cũ xoá cả đoạn. Nay `cut_junk` chỉ cắt câu rác, giữ phần còn lại nếu có từ 20 chữ cái, và gắn cờ. Không bài nào trong 27 bài hiện có bị lỗi này.
- **Sửa:** `integrity.holes` liệt kê; tab Đọc bài giảng cho nghe, phiên âm lại hoặc sửa.

### T2b. Rơi câu ngay trong đoạn có chữ · Cao · Chưa sửa

- **Bằng chứng:** người dùng nghe và xác nhận ba chỗ mất. Chạy lại trọn bài trên GPU cho đúng bản cũ, từng từ một; cùng tham số trên đoạn ngắn thì lấy lại được hai chỗ.
- **Nguyên nhân:** với câu ở 00:36:31, VAD cắt mất đầu câu (đã xác minh bằng mốc giờ của năm cấu hình). Với họ ở 00:30:31, nhiều khả năng cũng do VAD. Với họ ở 00:30:20, model không nhận ra ở mọi cấu hình.
- **Ảnh hưởng:** không có cờ nào đáng tin cho loại lỗi này.

### T3. Đoạn trải dài che khoảng bị cắt · Cao · Đã hiển thị, chưa đổi VAD

- **Bằng chứng:** một khối chứa tối đa 30 giây lời nhưng mốc giờ kéo từ lời đầu tới lời cuối. 307 đoạn dài hơn 60 giây, dài nhất 3390 giây.
- Phần vượt 30 giây trong các đoạn là ít nhất 11,26 giờ; khoảng ngoài mọi đoạn là 3,09 giờ.
- Trang đọc bài chỉ báo khoảng trống **giữa** các đoạn, nên người đọc không thấy phần bị cắt bên trong.
- **Chưa kết luận mất lời.** Tỷ lệ khung có âm thanh ở các đoạn trên 60 giây là 0,44, còn ở đoạn chép tốt trung vị là 0,73. Có cả im lặng lẫn âm thanh trong phần này.
- **Đề xuất:** đo cấu hình `vad_nhay` và `khong_vad` trên ca có bản chép tay rồi mới đổi mặc định.

### T4. Không tự thử lại khi kết quả xấu · Trung bình · Đã đánh dấu

- **Bằng chứng:** ở chế độ theo lô, thư viện chỉ dùng nhiệt độ đầu tiên; `compression_ratio_threshold`, `log_prob_threshold`, `no_speech_threshold` nằm trong mục "Unused Arguments".
- 65 đoạn (2811 giây) có compression ratio trên 2,4 vẫn nằm trong bản phiên âm và chỉ mục.
- **Sửa:** cờ `loop`; phiên âm lại từng đoạn theo yêu cầu.

### T5. Mốc giờ thô · Trung bình · Có tuỳ chọn, mặc định giữ nguyên

- **Bằng chứng:** thư viện đặt `without_timestamps=True` cho chế độ theo lô, nên mỗi khối thành một đoạn. Trung vị độ dài đoạn của các bài phần lớn từ 26 đến 60 giây; chỉ 3 đoạn dưới 3 giây.
- **Giải pháp:** `--fine-timestamps` (thử nghiệm). Phiên âm lại ở chế độ không VAD có mốc theo từ.
- **Chi phí:** chưa đo.

### T6. Không lưu độ tin cậy · Trung bình · Đã sửa cho bài mới

- **Bằng chứng:** bản cũ chỉ lưu `start`, `end`, `text`.
- **Sửa:** thêm `avg_logprob`, `no_speech_prob`, `compression_ratio` vào mỗi dòng; cấu hình và thời lượng thật sự được nghe vào `.meta.json`.
- **Tương thích:** mã cũ đọc được tệp mới và ngược lại. Bài cũ không có các số này cho tới khi phiên âm lại.

### T7. Cuối bản ghi · Trung bình · Đã đánh dấu

- 13 bài có đuôi từ 10 giây trở lên còn âm thanh (tổng 854 giây). Có thể là tiếng thu dọn, có thể là lời.
- Không tìm thấy lỗi nào trong mã ứng dụng làm cụt đuôi. Bản ghi 38 phút: độ dài giải mã độc lập khớp `.meta.json`, đoạn cuối kết thúc cách cuối tệp 9,4 giây.

### T8. Tên riêng ngắn không sửa được bằng từ điển · Trung bình · Chưa sửa (P1)

- **Bằng chứng:** `_load_glossary_cached` bỏ từ dưới 4 chữ; `apply_glossary` chỉ sửa từ từ 5 chữ và không có trong từ điển tiếng Nga.
- Họ Việt 3 chữ viết bằng chữ Nga vì vậy không bao giờ được sửa theo cách "gần giống". Chỉ dùng được dòng sửa cố định `sai => đúng`.

### T9. Ghép lời nhiều người · Trung bình · Chưa sửa (P2)

- Một khối 30 giây thành một đoạn, không tách người nói. Bật mốc giờ chi tiết chỉ tách câu, không cho biết ai nói.

### T10. Cấu hình mặc định được chọn theo số ký tự · Trung bình · Đã có công cụ thay thế

- `bench.py` xếp hạng theo ký tự/phút, tức là ảo giác cũng được tính là tốt.
- Trên hai đoạn 10 phút của lần đo 19/11, cấu hình đang dùng ra nhiều chữ nhất ở đoạn đầu (4826), nhưng ở đoạn sau thua hai cấu hình khác (3009 so với 3067 và 3050). Không đủ để nói cấu hình nào đúng hơn.

### T11. Nhầm ghi âm khi hai môn có bài trùng tên · Thấp · Đã sửa ở tab Đọc bài giảng

- `audio_for` tìm theo tên bài trên mọi môn. `lesson_audio` nay ưu tiên thư mục môn của bài. Các tab khác chưa đổi.

### T12. Whisper và Ollama có thể tranh VRAM · Chưa đo

- `process` nhả Whisper trước khi tóm tắt, nhưng không nhả Ollama trước khi phiên âm cả bài.
- Phiên âm lại một đoạn đã yêu cầu Ollama nhả model trước. Luồng phiên âm cả bài giữ nguyên, chờ số đo VRAM.

## Tình huống 00:30:20

- Câu thứ hai trong lời tham chiếu **đã có** trong bản phiên âm, nằm giữa một đoạn dài 34 giây bắt đầu trước đó khoảng 6 giây. Phần tên riêng ở đầu câu **không có**.
- Quanh mốc này có âm thanh và đoạn liền kề được chép, nên VAD không bỏ cả vùng.
- Kết luận được: đây là lỗi mốc giờ thô cộng với thiếu tên riêng, không phải mất cả câu.
- Người dùng đã nghe và xác nhận tên có trong bản ghi. Sáu cấu hình trên GPU đều không ra tên này, nên phiên âm lại không đủ; cần sửa tay hoặc thử gợi ý từ vựng (P1).

## Cờ cảnh báo bỏ sót những gì

Ba chỗ mất lời đã được người nghe xác nhận trong bản ghi 38 phút: cờ chỉ báo **1/3**, và là báo ở đoạn liền kề. Hai họ bị mất nằm trong một đoạn có mật độ chữ bình thường (6,2 ký tự/giây), nên không cờ nào bật. **Không có cờ không có nghĩa là đủ lời.** Mẫu này quá nhỏ để coi là tỷ lệ chung.

## Hiệu chỉnh ngưỡng cảnh báo

| Cờ | Điều kiện | Căn cứ |
|---|---|---|
| Thưa chữ | dưới 3 ký tự/giây, đoạn từ 10 giây | trung vị 7,0; phân vị 10% là 1,9 (1890 đoạn) |
| Trải dài | trên 60 giây | khối tối đa 30 giây lời: ít nhất một nửa đã bị cắt |
| Lặp | compression ratio trên 2,4 | ngưỡng mặc định của Whisper |
| Kém tự tin | logprob dưới −1,0 hoặc no-speech trên 0,6 | ngưỡng mặc định của Whisper |
| Khoảng trống còn tiếng | từ 10 giây, tỷ lệ khung có âm thanh từ 0,5 | 95% đoạn chép tốt đạt từ 0,51; trung vị khoảng trống là 0,33 |

"Khung có âm thanh" là khung 0,1 giây trong dải 200–3800 Hz, cao hơn nền ồn của bài 15 dB. Tiếng ồn cũng làm khung này bật. Các cờ là gợi ý nghe lại, **chưa đo tỷ lệ báo đúng**.
