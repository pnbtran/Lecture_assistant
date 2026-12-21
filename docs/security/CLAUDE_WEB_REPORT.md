# Tóm tắt bài giảng riêng tư bằng Claude trên web

Lecture Assistant v2.12.2 · 21/12/2026 · Windows · OFFLINE mặc định

**89/89 kiểm thử tự động đạt.** Đã kiểm thử hộp thoại bằng Edge với dữ liệu giả và máy chủ bằng API Claude giả. Không gọi Anthropic thật, không dùng bản ghi cá nhân, không cài thư viện, không thay đổi shared runtime hoặc ACL. Không stage hay commit.

## Hướng dẫn sử dụng

Mở lại start_assistant.bat từ môi trường đã có ANTHROPIC_API_KEY. Trong tab tự mở, chọn **Tóm tắt bằng Claude** cạnh nút Hỏi. Chọn một tệp trong data/lectures, nhập ID model Claude, chọn tiếng Việt hoặc tiếng Nga rồi bấm **Phiên âm và xem trước**. Không dán API key vào trình duyệt.

Whisper large-v3 chạy trên máy. Đọc toàn bộ JSON sắp gửi. Nhập cụm cần ẩn và bấm **Che và xem lại** nếu cần. Sau khi cuộn đến cuối, đánh dấu xác nhận quyền chia sẻ, nhập mã sáu chữ số và bấm **Gửi một lần cho Claude**. Mỗi lượt có tối đa 120 giây, không vượt quá hạn phiên web. Mọi lần che đều cần duyệt lại. Một bài nhiều đoạn cần xác nhận cho từng đoạn và thêm một lần cho bước tổng hợp.

Hủy trước khi gửi bằng **Hủy và đóng** hoặc Esc. Không thể thu hồi phần đã gửi. Khi mất kết nối sau khi bấm gửi, dịch vụ có thể đã nhận yêu cầu. Không tự gửi lại. Mỗi POST có thể phát sinh phí. Kết quả cuối hiển thị trên web và lưu ở index/claude-private/<mã lượt>/summary.txt. Các tệp part-*.txt và dữ liệu phiên âm đã tạo không bị xóa khi dừng. Che thông tin chỉ tác động tới yêu cầu hiện tại.

## Luồng dữ liệu và kiểm soát

- app/app.py cung cấp hộp thoại và các route POST nội bộ /api/claude/files, prepare, redact, cancel và confirm. Kiểm tra Host, Origin, phiên còn hạn, kiểu JSON, giới hạn dung lượng và no-store. Chỉ confirm có thể thực hiện POST tới Anthropic.
- app/claude_web.py liệt kê tệp cục bộ theo ID và kiểm tra lại phạm vi, loại tệp và liên kết. Người dùng chỉ chọn một tệp. Không đọc lịch sử, kho luận văn, glossary hay kết quả từ lần trước. Mỗi lần tạo thư mục dẫn xuất mới. Tác vụ phiên âm dùng khóa xử lý hiện có. Nếu máy bận, từ chối thay vì xếp hàng.
- app/claude_optin.py dùng chung cách tạo JSON với CLI. Máy chủ giữ bản UTF-8 đã xem và đối chiếu dấu SHA-256 từ văn bản hiển thị. Chỉ chấp nhận vé hiện hành, mã đúng và xác nhận rõ. Mã dùng để xác nhận ý định, không phải xác thực hai yếu tố. Khóa API chỉ gửi trong header tới https://api.anthropic.com/v1/messages. Không chuyển hướng hoặc tự thử lại.
- Mỗi lượt chỉ có một vé. Hủy, sửa hoặc thử gửi tiêu thụ vé trước khi xử lý tiếp. Bấm trùng không tạo thêm POST. Đồng hồ máy chủ có hiệu lực ngay cả khi JavaScript dừng. Khi phiên hết hạn trong lúc chờ phản hồi, phần đã hoàn thành được lưu tại máy, không cấp lượt mới.
- Giao diện dùng nội dung văn bản thuần cho JSON và kết quả. Không đưa bài vào lịch sử hỏi đáp, localStorage, sessionStorage hay dữ liệu đánh giá. Nhật ký index/claude-decisions.jsonl chỉ ghi metadata quyết định, không chứa prompt, mã duyệt, khóa hoặc bản tóm tắt.

## Kết quả kiểm thử

| Bộ kiểm thử | Đạt | Thời gian |
|---|---:|---:|
| Web Claude riêng tư | 22/22 | 0,494 giây |
| CLI Claude riêng tư | 25/25 | 0,597 giây |
| Claude đã có | 10/10 | 0,050 giây |
| Bảo mật ứng dụng | 25/25 | 2,012 giây |
| Sao lưu và phục hồi | 7/7 | 0,370 giây |

Kiểm thử web gọi trực tiếp HTTP handler với luồng byte giả, chặn socket, mô phỏng phiên âm và lớp HTTPS. Hai đoạn và một bước tổng hợp tạo đúng ba POST sau ba lần duyệt. Mỗi thân yêu cầu khớp từng byte với bản xem trước. Đã kiểm tra hủy tổng hợp, mã và nội dung sai, vé cũ, hết phiên trong xử lý, thay đổi khóa, đích ngoài, tệp ngoài phạm vi, nhật ký lỗi, redirect, thiếu model hợp lệ, khóa bận, bấm trùng và đầu ra không tin cậy.

Edge headless chạy trang HTML cục bộ với fetch giả ở hai độ rộng hiển thị 1234 và 496 px. Đạt thao tác mở, chọn bài, xem trước, che chữ, từ chối mã cũ, bấm gửi hai lần chỉ có một yêu cầu giả, hiển thị thẻ HTML dạng chữ, đóng và xóa kết quả khỏi hộp thoại. Chrome headless không khởi động được trong môi trường này. Không dùng kết quả Edge để chứng nhận Chrome.

Đo 10 lượt mô phỏng bài hai đoạn sau một lần làm nóng, trung vị 27,72 ms. Một lượt đo riêng có đỉnh cấp phát Python 482.643 byte, gồm mã kiểm thử. Không có kết nối socket trong phép đo. Đây không phải thời gian phiên âm hoặc độ trễ dịch vụ thật.

### Chạy lại tại gốc dự án

~~~powershell
$python = '..\runtime\python_env\Scripts\python.exe'
foreach ($suite in 'test_claude_web','test_claude_private','test_claude_optin','test_security','test_recovery') {
    & $python -I -B -X utf8 "tests/$suite.py"
    if ($LASTEXITCODE -ne 0) { throw "Test failed: $suite" }
}
~~~

## Giới hạn và quay lui

Chưa kiểm tra trình duyệt nối trực tiếp với máy chủ thật trong cùng phiên, model Whisper thật, GPU, TLS và tài khoản Claude thật, giá, chất lượng tóm tắt, bộ v2.13 hoặc quyền Windows của tài khoản thứ hai. Rủi ro ACL rộng trong P0.3 còn tồn tại. Người dùng cần tự rà thông tin nhận dạng trong lời giảng và từng bản tổng hợp. Giới hạn một lượt chờ duyệt cho mỗi ứng dụng. Đóng tab không thu hồi POST đã gửi. Phiên âm dài hơn phiên web cần khởi động lại và chuẩn bị lại.

Khi nghi ngờ, hủy ở bước duyệt và giữ OFFLINE. Để vô hiệu hóa Claude, chạy lại ứng dụng trong môi trường không cấp ANTHROPIC_API_KEY. Không có migration cơ sở dữ liệu. Khi cần quay lui mã, loại riêng tích hợp web và giữ các thay đổi không liên quan, không khôi phục tự chọn cloud, không xóa nguồn hay bản kết quả.
