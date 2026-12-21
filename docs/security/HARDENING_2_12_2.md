# Lecture Assistant v2.12.2 · Biên bản triển khai thử nghiệm

> Cập nhật sau biên bản ban đầu. Đã khôi phục lựa chọn Claude CLI có điều kiện và diễn tập phục hồi giả lập. Xem [biên bản P0.3](P0_3_REPORT.md).


21/12/2026 · Mốc so sánh Git 6ff5857 · Python 3.12.16 trên Windows · Chưa duyệt phát hành

Đã sửa mã trong cây làm việc hiện tại. Không cài đặt, tải model, gọi Internet, đổi ACL hoặc shared runtime, sửa dữ liệu học tập, stage hay commit. Chạy Python có sẵn với -B. Không sử dụng dữ liệu thật. Các tệp v2.13 xuất hiện đồng thời trên nhánh dev/v2.13-v2.15. Chưa xác minh tích hợp API phản hồi, lịch sử, đo model và eval của phiên bản đó. Không dùng kết quả dưới đây để chứng nhận toàn nhánh.

## Trạng thái theo lộ trình

| Nhóm | Đã thực hiện | Chưa đạt hoặc cần kiểm chứng |
|---|---|---|
| P0.1 · LA-01/02/07/10 | Loại client Claude/Gemini. CLI, web, OCR, RAG và watcher dùng chung chính sách local. Chặn proxy môi trường, redirect, host ngoài, model không duyệt và metadata từ xa. Whisper local_files_only, tắt telemetry HF. Bốn BAT đặt OLLAMA_NO_CLOUD cho tiến trình mới. Trang ôn thi không CDN. security_check không tra cứu Internet hay ghi báo cáo. | Chưa kiểm tra tiến trình Ollama đang chạy, tính đúng của metadata, cache Whisper thật, hành vi native hoặc log mạng của hệ điều hành. Không bảo đảm offline của daemon chỉ bằng biến môi trường. |
| P0.2 · LA-03/05/06 | Tắt tìm và media luận văn, bỏ đọc thuật ngữ chéo. Web dùng mã mở một lần trong 120 giây, cookie HttpOnly SameSite Strict, phiên 30 phút, kiểm Origin cho POST, no-store. Lưu lịch sử khi chọn rõ. Eval init dùng mẫu mới. | Chưa tái bật tìm chung theo quyền từng lượt. Chưa tự động luân chuyển lịch sử, chưa kiểm tra trình duyệt thật. Cookie loopback không cô lập theo cổng. Không chạy song song dịch vụ loopback không tin cậy. |
| P0.3 · LA-04/12 | Đọc lại ACL, diễn tập sao chép và phục hồi chỉ mục giả trong thư mục tạm, kiểm tra lỗi trước commit. | Còn quyền rộng. Chưa có backup độc lập đã chứng thực, kiểm thử hai tài khoản và hai dự án, diễn tập mất ổ hoặc RPO/RTO thật. |
| P1.1 · LA-09/13 | setup.ps1 dừng trước thay đổi đầu tiên. Mở rộng .gitignore. security_check kiểm đường dẫn staged theo danh sách cho phép, không in tên riêng. | Chưa có digest đáng tin cho model, trình cài và lock, chưa chạy cài đặt, CI, CodeQL hoặc kiểm bí mật trong nội dung. Danh sách đường dẫn không phải hook bắt buộc. |
| P1.2 · LA-08/11 | Tài liệu giới hạn 50 MiB, PDF 500 trang, XLSX 200 MiB sau giải nén, 250.000 ô, ảnh 25 MP. Từ chối XLSM và ảnh lỗi. Worker riêng cho PDF, bảng và đọc đề, timeout 120 giây, đầu ra 32 MiB. SHA-256 cho dấu tệp, chặn nguồn ngoài thư mục khi xử lý đề, từ chối thiếu vector. TSV lọc công thức và trang thẻ escape nội dung. | Chưa giới hạn RAM ở cấp hệ điều hành hoặc cô lập hoàn toàn native parser, chưa kiểm hết junction, CLI tùy chỉnh, Markdown, trích dẫn và dữ liệu RAG sai. Không mở tệp chưa tin cậy trên máy thật. |
| P2 | Kiểm thử tự động và đo mốc giả lập bên dưới. | Chờ kiểm thử độc lập, UI thật, GPU, model thật và hồi quy liên dự án trước phát hành. |

## Đánh giá module mới

- app/offline.py chỉ nhận ba route ứng dụng tại 127.0.0.1:11434, tự kiểm tra /api/show trước khi gửi prompt, ảnh hoặc embedding. Chấp nhận qwen3.5:9b, bge-m3, bge-m3:latest, gemma3:4b. Không có cơ chế cấp quyền ONLINE hoặc MAINTENANCE trong bản này. Một dịch vụ giả mạo cục bộ vẫn có thể khai sai thông tin. Chưa ghim digest và có thêm độ trễ một lần kiểm tra mỗi yêu cầu.
- app/document_worker.py nhận tên tệp và loại việc qua stdin. Python -I -B, audit hook chặn socket, ghi và sinh tiến trình, không chuyển stderr thành báo cáo. Chạy dưới cùng tài khoản, hook không thay thế sandbox hệ điều hành. Kiểm thử CSV, XLSX, PDF trắng, lỗi và timeout giả lập.
- tests/test_security.py dùng dữ liệu tổng hợp trong thư mục tạm, chặn kết nối khi chạy trực tiếp, giả lập client/model. Không nhập dữ liệu từ thesis_assistant. Không thêm thư viện mới.

## Kết quả kiểm thử

Tại thư mục gốc, chạy trong PowerShell

~~~powershell
& ..\runtime\python_env\Scripts\python.exe -I -B -X utf8 tests/test_security.py
~~~

**25/25 đạt trong 2,033 giây** ở lần chạy chốt. Kiểm thử gồm tự chọn LLM khi có khóa giả và thiếu dịch vụ, cache Whisper trống giả lập, từ chối đích và redirect, đường OCR/RAG hợp lệ, phiên hết hạn và dùng lại, Host/Origin, Range media, lưu tự chọn, cách ly chỉ mục và eval, staging, tài liệu, khôi phục và lỗi thiếu embedding. Không ghi nhận yêu cầu connect, DNS, sendto hay bind ngoài phép dò IPv6 loopback của urllib3 đã bị chặn trước thực thi. Lần đầu bộ kiểm thử tính nhầm phép dò này là kết nối và đọc sai kết quả mock. Đã sửa và chạy lại. Không có kết luận về lưu lượng daemon thật.

- 8/8 CLI --help trả 0 gồm lecture_tool, rag, boards, bench, watch, eval, exam, terms. Không chạy BAT, không khởi động model hoặc trình cài.
- Node kiểm tra cú pháp JS trang chính và trang thẻ. Mô phỏng DOM tối thiểu mở, lật và đánh dấu thẻ thành công. Không thay thế kiểm thử trình duyệt thật.
- Git diff --check với cr-at-eol đạt. 7/7 đường dẫn giả được git check-ignore loại bỏ. Staging trống tại thời điểm kiểm tra.
- Chưa chạy toàn bộ test v2.13 đang soạn đồng thời. Ví dụ test_app_api.py giả định không có phiên và mặc định ghi history.jsonl. Cần cập nhật fixture xác thực và lưu tự chọn trước khi ghép hai phiên bản.

### Hiệu năng

Cùng fixture văn bản 10.200 byte, 9 đoạn, vector giả hai chiều, 30 lần dựng lại sau một lượt làm nóng. Hash nguồn khớp. Chỉ đo Python bằng tracemalloc, không phải RAM toàn máy.

| Chỉ số | 6ff5857 | Bản thử |
|---|---:|---:|
| Trung vị | 8,18 ms | 9,54 ms |
| Đỉnh cấp phát Python | 100.246 byte | 154.561 byte |
| Chỉ mục | 11.570 byte | 11.642 byte |

Tăng 1,36 ms trên mẫu nhỏ. Chưa có ngưỡng chấp nhận, không suy rộng ra GPU, audio, PDF hoặc kho lớn. Cần đo VRAM và độ trễ /api/show với model đã duyệt.

### Ma trận ACL đọc từ máy

| Nơi | BUILTIN Users | Kế thừa | Quyền đề xuất |
|---|---|---|---|
| data | Đọc, thực thi, ghi | Không | Chủ máy quản lý, tác vụ chỉ đọc gốc và ghi vùng dẫn xuất |
| index | Đọc, thực thi, ghi | Không | Chỉ chủ máy và tác vụ lập chỉ mục được ghi |
| runtime/python_env | Đọc, thực thi, ghi | Có | Tài khoản chạy chỉ đọc và thực thi, quyền ghi dành cho bảo trì đã duyệt |

ACE Allow chưa chứng minh quyền hiệu lực của mọi tài khoản. Không thay ACL khi chưa có bản lưu quyền, bản sao xác minh và kết quả thử trên vùng cách ly của cả hai dự án.

## Sử dụng thử và quay lui

Dùng bản sao cách ly với dữ liệu tổng hợp. Mở tab tự động từ start_assistant.bat. Khi hết phiên, khởi động lại. Cập nhật chỉ mục để tạo index/lecture-v2 mới. Lịch sử tự chọn ở lecture_history.jsonl bên trong đó. Chỉ mục cũ giữ nguyên, không có migration tại chỗ. HTML ôn thi cũ có thể vẫn truy cập CDN, chỉ dùng trang mới tạo. Công thức hiển thị dạng chữ, tiến độ thẻ chỉ trong phiên. Không tự chuyển hoặc xóa lịch sử cũ.

Khi thấy gửi ngoài phạm vi, đọc chéo, mất trích dẫn hoặc sai hash, dừng tác vụ và giữ nguyên bản gốc. Chủ máy phục hồi bản mã đã kiểm chứng ở thư mục tách biệt, đối chiếu manifest, quyền và hash, thử với fixture trước. Không reset cây đang có công việc v2.13, không khôi phục tự chọn cloud và không cho phiên bản cũ dùng schema mới. Nếu chưa có bản an toàn thì giữ tính năng tắt. Chưa diễn tập quay lui ứng dụng đầy đủ.

**Quyết định** — Chờ xác minh P0.3 và kiểm thử độc lập. Không phê duyệt phát hành trên dữ liệu thật.
