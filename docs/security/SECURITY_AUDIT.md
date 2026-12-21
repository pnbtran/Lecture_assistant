# Kiểm toán phòng thủ v2.12.1 · 21/12/2026

**Ưu tiên trước khi dùng dữ liệu thật** — khóa đường ra mạng, tách luận văn và rà quyền ghi rộng. Chưa có bằng chứng kết luận dữ liệu đã bị gửi đi hoặc sửa trái phép.

Đối chiếu README §4–7, cây làm việc tại 6ff5857, mã Python, BAT, setup, manifest gói, danh sách Git và ACL thư mục. Chỉ đọc tĩnh, không mở nội dung học tập, không chạy ứng dụng, trình cài, kiểm tra mạng hoặc mô phỏng tấn công. Đường dẫn Python dưới đây tính từ app/. Dòng tham chiếu theo bản kiểm toán. High ảnh hưởng trực tiếp bí mật hoặc tính toàn vẹn, Medium cần thêm điều kiện hoặc ảnh hưởng khả dụng, Low là thiếu sót hạn chế. Chi phí ước tính cho một kỹ sư, chưa gồm thời gian duyệt.

## Biện pháp đã có

- app.py:33–41,144–153,352–373,463–478,853 giới hạn loopback, Host, Origin nếu có, Fetch Metadata, POST JSON tối đa 1.000.000 byte, header chống nhúng và kiểm tra đường dẫn media. Đây không phải giới hạn kích thước tệp nhập từ ổ đĩa. Không thấy CORS cho phép mọi origin ở handler. Origin có thể vắng mặt.
- rag.py:780,867–869 mặc định không tìm luận văn. app.py:671 dùng ô chọn. phien_am.bat chỉ định Ollama. Các luồng khác cần xét riêng.
- rag.py:309–311 đọc bảng ở chế độ chỉ đọc, lấy giá trị. rag.py:435–439,527–530 có tệp tạm và dấu commit chỉ mục. app.py:286–287 thay tệp cấu hình qua os.replace. Đây chưa phải backup.
- .gitignore loại data/, index/, _archive/, nhiều loại media, .env và khóa. requirements-lock.txt ghim phiên bản. Không thấy workflow Actions, CodeQL hay thư mục tests được Git theo dõi tại bản này. Chưa xác minh cài đặt phía máy chủ Git.

## Phát hiện và tiêu chí đóng

“Xác nhận” chỉ áp dụng cho hành vi mã hoặc ACL nêu trong bằng chứng. Kiểm tra sau sửa đều là kế hoạch dùng fixture giả, không kết nối thật.

### LA-01 · High · CLI tự chọn cloud

- **Xác nhận** — lecture_tool.py:1061–1076,1230,791–808 chọn Claude/Gemini trước Ollama nếu có biến khóa khi dùng auto.
- **Tác động** — Prompt tóm tắt có thể ra ngoài dù người dùng chỉ muốn xử lý nội bộ.
- **Phòng vệ** — Mặc định local, cấm fallback, chặn cloud tại lớp gửi. Ước tính 1–2 ngày công.
- **Kiểm tra sau sửa** — Đặt khóa giả, tắt Ollama, xác nhận không tạo client cloud và không gửi.

### LA-02 · High · Đích Ollama và OCR

- **Xác nhận** — rag.py:76–100, boards.py:122–127, lecture_tool.py:812–821 dùng OLLAMA_HOST từ môi trường. Chưa xác minh cloud của daemon.
- **Tác động** — Ảnh, truy vấn và chunk có thể tới đích ngoài máy.
- **Phòng vệ** — Giới hạn loopback cố định, loại proxy và redirect, chỉ dùng model nội bộ đã duyệt, kiểm tra daemon. Ước tính 2–3 ngày công.
- **Kiểm tra sau sửa** — Mock đích ngoài, chuyển hướng và model cloud, tất cả bị từ chối trước khi gửi.

### LA-03 · High · Cách ly luận văn

- **Xác nhận** — terms.py:57–59,127 gọi thesis_terms() khi tạo tập gợi ý. app.py:452–455 phục vụ media luận văn không kiểm tra quyền tìm chung theo lượt.
- **Tác động** — Thuật ngữ hoặc tệp dự án khác có thể xuất hiện trong phiên bài giảng.
- **Phòng vệ** — Bỏ đọc tự động, cấp quyền theo lượt và tài nguyên cho cả tìm kiếm và media. Ước tính 2–4 ngày công.
- **Kiểm tra sau sửa** — Theo dõi mở tệp giả trong luồng thường, số lần đọc thesis bằng 0. Quyền hết hạn phải chặn media.

### LA-04 · High · Quyền NTFS

- **Xác nhận** — Get-Acl tại data/, index/ và ../runtime/python_env ghi nhận ACE Allow cho BUILTIN\\Users có Write, ReadAndExecute, kế thừa thư mục và tệp. Chưa tính quyền hiệu lực từng tài khoản.
- **Tác động** — Người dùng cục bộ khác có thể đọc, thêm dữ liệu sai hoặc ảnh hưởng môi trường thực thi.
- **Phòng vệ** — Lập ma trận quyền, lưu ACL cũ, thử trên bản cách ly, tách quyền ghi runtime khỏi tài khoản chạy. Cần duyệt riêng cho cả hai dự án. Ước tính 2–4 ngày công.
- **Kiểm tra sau sửa** — Kiểm tra quyền hiệu lực trên bản thử với hai tài khoản chuẩn và chạy hồi quy cả hai dự án.

### LA-05 · High · Lịch sử và đánh giá

- **Xác nhận** — app.py:458–459,590–595 lưu câu hỏi, trả lời, nguồn và kiểm tra vào history.jsonl. eval.py:118–132 có luồng chuyển lịch sử thành câu hỏi.
- **Tác động** — Dữ liệu hỗn hợp có thể tồn tại lâu và lan sang đánh giá. Đọc 50 mục không giới hạn lưu.
- **Phòng vệ** — Tắt lưu mặc định, phân vùng theo phạm vi, yêu cầu duyệt riêng khi xuất, đặt hạn lưu. Ước tính 2–3 ngày công.
- **Kiểm tra sau sửa** — Kiểm tra phiên hỗn hợp không vào lịch sử thường, eval hay báo cáo. Dùng đồng hồ giả kiểm hạn.

### LA-06 · Medium · Phiên web nội bộ

- **Xác nhận** — app.py:352,452–470 dựa vào thông tin yêu cầu, không thấy xác thực phiên tại đường đọc history và media.
- **Tác động** — Tiến trình cục bộ có thể đọc nội dung nếu truy cập được dịch vụ.
- **Phòng vệ** — Phiên ngắn hạn, xác thực từng route, chống CSRF và no-store. Ước tính 2–3 ngày công.
- **Kiểm tra sau sửa** — Kiểm thử handler với phiên thiếu, hết hạn và hợp lệ, chỉ phiên đúng phạm vi được đọc.

### LA-07 · High · Tài nguyên HTML từ xa

- **Xác nhận** — exam.py:189–198,225 xuất trang ôn thi nạp CSS và JavaScript KaTeX từ jsDelivr.
- **Tác động** — Mở HTML có thể phát sinh mạng và chạy mã bên thứ ba trong trang chứa học liệu.
- **Phòng vệ** — Đóng gói bản đã xác minh hoặc hiển thị công thức dạng chữ, CSP chặn mạng. Ước tính 1–2 ngày công.
- **Kiểm tra sau sửa** — Mở trang giả trong trình duyệt cách ly, ghi nhận 0 yêu cầu ngoài và nội dung hiển thị đúng.

### LA-08 · Medium · Parser và tài nguyên

- **Xác nhận** — rag.py:294,309–311,384–395,1293 chọn theo đuôi, có luồng đọc toàn bộ trang. boards.py:110,124 xử lý ảnh, timeout HTTP 600 giây. Chưa thấy hạn mức chung cho parser.
- **Tác động** — Tệp lớn, hỏng hoặc nén mạnh có thể chiếm RAM và làm treo tác vụ.
- **Phòng vệ** — Áp dụng ngân sách theo SECURITY_POLICY, worker ít quyền và dọn tạm khi lỗi. Ước tính 3–5 ngày công.
- **Kiểm tra sau sửa** — Fixture đúng ngưỡng, vượt ngưỡng và hỏng phải kết thúc đúng hạn, không để chỉ mục dở.

### LA-09 · High · Cài đặt dùng chung

- **Xác nhận** — setup.ps1:53,70,98–99,144–148 đặt biến User, tải trình cài, pull model, nâng pip và có fallback requirements.txt. Lock không có --hash.
- **Tác động** — Sai nguồn hoặc lệch phiên bản có thể ảnh hưởng hai dự án.
- **Phòng vệ** — Tách bảo trì, xác minh chữ ký và digest, khóa cả phụ thuộc bắc cầu, dừng nếu thiếu lock. Ước tính 3–5 ngày công.
- **Kiểm tra sau sửa** — Trong môi trường thử, thiếu lock hoặc sai digest phải dừng trước cài. Đối chiếu manifest hai dự án.

### LA-10 · Medium · Mạng khi bảo trì và tải model

- **Xác nhận** — security_check.py:127,143,158,181,218–219,237 gọi dịch vụ ngoài, ghi thử và xuất báo cáo dù README §7 mô tả chỉ đọc. lecture_tool.py:128,161 và bench.py:92 dùng WhisperModel với download_root.
- **Tác động** — Có thể lộ metadata gói hoặc tải model khi thiếu cache.
- **Phòng vệ** — Tách kiểm tra tĩnh, tải trước có duyệt, buộc local_files_only và sửa hướng dẫn. Ước tính 1–3 ngày công.
- **Kiểm tra sau sửa** — Cache trống phải báo thiếu model, kiểm tra offline không gọi HTTP và không ghi thử.

### LA-11 · Medium · RAG và đầu ra

- **Xác nhận** — rag.py:384–395,867–885,925,990 đưa nguồn vào ngữ cảnh và hướng dẫn trích dẫn. app.py:779,824,846 có innerHTML và sử dụng esc ở nhiều vị trí. Chưa kiểm chứng toàn bộ ngữ cảnh render.
- **Tác động** — Tài liệu sai hoặc chỉ dẫn lẫn trong nguồn có thể làm lệch câu trả lời, đầu ra có thể bị hiểu như mã.
- **Phòng vệ** — Kiểm nguồn, kiểm quyền trước retrieval, phân cách dữ liệu, render văn bản và xác thực trích dẫn bằng code. Ước tính 3–5 ngày công.
- **Kiểm tra sau sửa** — Nguồn giả ngoài phạm vi không được truy hồi. Chuỗi đánh dấu hiển thị nguyên văn, không tạo tác động phụ.

### LA-12 · Medium · Khả năng phục hồi

- **Chưa xác minh** — rag.py:435–439,527–530 có commit cục bộ. Chưa có bằng chứng bản sao độc lập, mã hóa hay biên bản restore trong phạm vi đọc.
- **Tác động** — Không bảo đảm khôi phục sau mất ổ hoặc ghi sai.
- **Phòng vệ** — Áp dụng BACKUP_RECOVERY và lưu biên bản đã lọc. Ước tính 2–4 ngày công.
- **Kiểm tra sau sửa** — Phục hồi vào thư mục trống, so hash và đo RPO/RTO.

### LA-13 · Low · Git và CI

- **Xác nhận** —  .gitignore không bao phủ chung *.srt, *.csv, *.xlsm hoặc *.sqlite ngoài vùng loại trừ. git ls-files .github không trả workflow.
- **Tác động** — Dẫn xuất chép ra ngoài data/ có thể được stage.
- **Phòng vệ** — Dùng allowlist, kiểm tra staged offline, CI quyền đọc và fixture tổng hợp. Ước tính 1–2 ngày công.
- **Kiểm tra sau sửa** — Thử git check-ignore và kiểm tra staging trong repo tạm, xác nhận tệp giả bị chặn.

## Cần kiểm chứng thêm

Chưa chạy functional, regression, security động, privacy động, benchmark hoặc restore. Chưa xác minh cổng thực tế, proxy, telemetry thư viện, cấu hình cloud Ollama, nguồn gói đã cài, chữ ký model, BitLocker, backup, lịch sử Git hay quyền CI từ xa. Không tra cứu CVE trực tuyến. Không suy ra máy an toàn từ việc không thấy cấu hình trong repo. Xem SECURITY_ROADMAP để phân kỳ và SECURITY_CHECKLIST để ghi bằng chứng.
