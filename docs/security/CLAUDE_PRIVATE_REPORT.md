# Claude API · Tóm tắt bài giảng riêng tư

Lecture Assistant v2.12.2 · 21/12/2026 · Kiểm thử cục bộ trên Windows

**67/67 kiểm thử đạt với dữ liệu giả.** Không gọi Claude thật, không đọc bài giảng cá nhân, không thay đổi shared runtime, ACL hoặc cài dependency. Chưa đánh giá chất lượng tóm tắt của Claude thật.

## Cách dùng

Từ gốc dự án, trong PowerShell tương tác có sẵn ANTHROPIC_API_KEY, thay đường dẫn và ID model mẫu. Không đưa khóa vào lệnh.

~~~powershell
& ..\runtime\python_env\Scripts\python.exe -B -X utf8 app\lecture_tool.py ".\data\lectures\MonHoc\Bai01.m4a" --llm claude --claude-data private --llm-model "ID-MODEL-CLAUDE" --lang vi
~~~

Chỉ dùng một tệp nội bộ có quyền chia sẻ với Anthropic. Mặc định vẫn OFFLINE. Không có API key hoặc không có terminal tương tác thì dừng. Các lối vào web, watcher, RAG và auto không tự bật Claude.

- **CHE** cho phép thay mọi lần xuất hiện của một cụm chữ trong yêu cầu hiện tại. Xem lại và duyệt bằng mã mới. Không thay bản gốc, không tự che các đoạn khác.
- **GUI kèm mã hiển thị** xác nhận quyền chia sẻ và cho phép một POST trong 120 giây. Từng đoạn và phần tổng hợp phải duyệt riêng. Bài chỉ có một đoạn dùng luôn kết quả đó.
- **Enter, Esc, sai mã, quá hạn** dừng xử lý tiếp. Hủy không thu hồi phần đã gửi. Sau lỗi không tự thử lại. Nếu mất liên lạc sau khi gửi, có thể nhà cung cấp đã nhận yêu cầu.
- **Kết quả** ở index/claude-private trong thư mục ngẫu nhiên mới mỗi lần chạy. summary.txt là bản cuối, part-*.txt là từng phần. Bản phiên âm và metadata cục bộ vẫn tồn tại sau khi che hoặc hủy. Nhật ký quyết định ở index/claude-decisions.jsonl.

## Kiểm soát và giới hạn

app/lecture_tool.py kiểm tra lựa chọn CLI, chỉ nhận một tệp trong data/lectures. app/claude_optin.py kiểm tra phạm vi và liên kết, dùng phiên âm local không ghép glossary, lịch sử hay dữ liệu luận văn. Yêu cầu chỉ gồm model, giới hạn token, chỉ dẫn tóm tắt và văn bản. Không đính kèm audio hoặc metadata tệp. Đích cố định là HTTPS POST https://api.anthropic.com/v1/messages. Khóa chỉ dùng trong header xác thực. Không dùng proxy từ môi trường, không theo chuyển hướng. Kiểm thời hạn trước và sau bắt tay TLS. Không gửi nếu ghi quyết định thất bại trước POST.

Bản xem trước hiện toàn bộ JSON trên terminal. Người vận hành cần tự rà quyền và thông tin cá nhân còn trong lời giảng. Đầu ra mô hình là văn bản không tin cậy. Kiểm thử không chứng minh nội dung tự động ẩn danh, quyền truy cập Windows đã đủ chặt hoặc chính sách giữ dữ liệu của nhà cung cấp. Rủi ro ACL rộng từ P0.3 vẫn còn. Không đổi quyền thư mục trong đợt này.

## Kết quả kiểm thử

| Bộ | Đạt | Thời gian |
|---|---:|---:|
| test_claude_private.py | 25/25 | 0,580 giây |
| test_claude_optin.py | 10/10 | 0,059 giây |
| test_security.py | 25/25 | 2,066 giây |
| test_recovery.py | 7/7 | 0,379 giây |

Bộ riêng tư chặn socket bằng audit hook khi chạy trực tiếp, mô phỏng HTTPS và Whisper, dùng khóa giả và thư mục tạm. So sánh từng byte JSON với nội dung xem trước. Bài hai đoạn tạo đúng ba POST giả khi duyệt đầy đủ. Duyệt đoạn đầu rồi hủy đoạn hai chỉ tạo một POST. Kiểm tra hủy bước tổng hợp, mã cũ sau khi che, đổi model hoặc đích, lỗi nhật ký, hiển thị thiếu, hết giờ trong TLS, phím Windows mô phỏng, từ chối tệp ngoài phạm vi, khóa trong văn bản, redirect và trở về auto. Nguồn giả không thay đổi.

~~~powershell
$python = '..\runtime\python_env\Scripts\python.exe'
foreach ($suite in 'test_claude_private','test_claude_optin','test_security','test_recovery') {
    & $python -I -B -X utf8 "tests/$suite.py"
    if ($LASTEXITCODE -ne 0) { throw "Test failed: $suite" }
}
~~~

Chưa thử với tài khoản Claude thật, TLS thật, chi phí, model thật, audio cá nhân, GPU, độ trễ thực, RAM/VRAM, người duyệt độc lập hoặc bộ v2.13 riêng. Không có migration. Khi nghi ngờ, hủy trước khi gửi, dừng CLI, giữ auto hoặc none. Không chuyển dữ liệu riêng tư sang nhãn public. Khi quay lui mã, giữ nguyên kết quả cục bộ, không khôi phục chuyển cloud tự động.

## Duyệt Claude trên web · v2.12.2

Biên bản phía trên mô tả CLI tại thời điểm kiểm thử. Giao diện web đã bổ sung quy trình duyệt độc lập theo từng yêu cầu.

Xem [biên bản web](CLAUDE_WEB_REPORT.md).
