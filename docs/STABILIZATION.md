# Lecture Assistant · Ổn định và bảo trì

## Bảo trì II · Kiểm tra sau PR #18

**Quyết định ngày 01/01/2027** — Giữ bản tích hợp ở trạng thái thử nghiệm. Chưa đủ bằng chứng để gắn thẻ ổn định. Mốc đối chiếu là `ddf0625` trên `main`. Các số liệu ngày 30/12 ở phần sau thuộc đợt trước.

| Phép kiểm tra | Kết quả và giới hạn |
|---|---|
| Windows, Python 3.12.16 | Chạy `python -B -m unittest discover -s tests` trên bản sao cách ly. Đạt 422/422, gồm 4 ca dùng công cụ sao lưu cục bộ ngoài repo. |
| Giao diện | `node --check` đạt với cả 6 tệp JS. Đạt 15 ca MathML bằng bộ thử cục bộ ngoài repo. Chưa thao tác trực tiếp trên trình duyệt trong lượt này. |
| Máy chủ | Khởi động hai lần trên cùng cổng loopback với thư mục dữ liệu trống. Đọc được trang và trạng thái qua HTTP. Máy chủ từ chối lần mở trùng cổng, mã mở phiên đã dùng và cookie của lần chạy trước. |
| Cài đặt | Tắt tự xử lý, dừng tiến trình và mở lại. Trạng thái tắt được giữ. Nếu thiếu hẳn `data/`, lưu trả HTTP 500. Tạo riêng thư mục này trên bản thử mới rồi chạy lại thì đạt. Trình cài vẫn bị khóa. |
| Phục hồi | `python -B app/recovery.py` trên dữ liệu giả lập cho kết quả full 3, delta 2, restored 4, rollback 3. Dữ liệu nguồn không đổi. |
| GitHub | PR #18 đã hợp nhất. Ảnh chụp Code scanning trên `main` ghi nhận 0 cảnh báo mở. Theo dõi riêng Dependabot #1 về Pillow. |

Lượt thử máy chủ dùng trực tiếp `app.main()` với bước mở trình duyệt được thay bằng trình nhận mã phiên trong bộ thử. Chưa kiểm tra đường khởi động BAT, Ollama và Whisper chạy đồng thời hay chất lượng phiên âm bài dài trong lượt này.

## Bảo trì I · 30/12/2026

## Cập nhật sau khi tách các commit bảo trì

Ngày 30/12/2026, nhánh `maintenance/v2.17-stabilization` đã ghi nhận mã và kiểm thử đến `a16c9ff`. Đây là bản phát triển. Các kết quả bên dưới được đo cục bộ, chưa có kết quả GitHub Actions hoặc CodeQL cho bản tích hợp.

| Hạng mục | Bằng chứng và giới hạn |
|---|---|
| Kiểm thử trên Windows, Python 3.12.16 | Bản sao cách ly có 369 ca. 365 đạt, 4 bỏ qua vì thiếu công cụ sao lưu riêng. Khi bổ sung công cụ cục bộ và chạy riêng `test_backup_tool.py`, cả 4 ca đạt. Không đưa `_archive/` vào Git. |
| Phục hồi | `app/recovery.py` đạt trên dữ liệu giả. Trong lần diễn tập riêng trước đó, công cụ sao lưu đã phục hồi thử 339 tệp từ bản sao học liệu và chỉ mục. Đã kiểm tra hash, tính toàn vẹn và nội dung logic của hai cơ sở dữ liệu SQLite. Bản tạm đã xóa. Vẫn cần kho lưu lâu dài trên thiết bị độc lập. |
| Chỉ mục | 1.311 đoạn khớp 1.311 hàng embedding, mỗi hàng 1.024 chiều, không có giá trị vô hạn hoặc NaN. Chất lượng truy xuất cần đánh giá riêng. |
| Whisper | Đã thử đổi `large-v3` → `turbo` → `large-v3` trên 55,94 giây cuối một bài, CUDA float16, tắt VAD. Cả ba lượt đều sinh văn bản. Chưa có bản chép tay để đo độ chính xác. |
| Git và dependency | Sau fetch, `origin/main` tại `b06b25a` khác mốc nền `9e0670e` ở phiên bản Pillow trong lock. Các phép thử trên dùng Pillow 13.0.0. Cần thử lại với 13.1.0 trong môi trường tách biệt. |

**Lưu ý về ZIP cũ.** Gói bảo trì ban đầu không khớp mã hiện tại. Không dùng gói đó để cập nhật hoặc hoàn tác nhánh này. Hướng dẫn áp dụng ZIP phía dưới chỉ dành cho mốc thử ban đầu.

## Kết quả lịch sử của bản thử ban đầu

**Chưa đủ điều kiện tiếp tục roadmap hoặc phát hành.** Đã kiểm thử bản thử cách ly trên Windows. Ổ cài đặt chỉ cho đọc trong phiên làm việc này. Mã đang dùng, lịch sử Git, runtime chung, model, học liệu và chỉ mục thật được giữ nguyên.

- 353 kiểm thử đạt trong từng môi trường. Đã dựng lại môi trường Python ngoại tuyến và diễn tập hoàn tác mã.
- Bài thật 2 giờ 8 giây chạy được trên GPU 8 GB, đỉnh toàn GPU 7.701/8.151 MiB. Khoảng cuối còn gần 56 giây cần nghe lại.
- Chưa có bản chép tay được duyệt để tính WER/CER. Trích dẫn và khả năng báo thiếu thông tin chưa ổn định qua các lượt sinh.
- Mỗi lần áp dụng gói chỉ thay mã, kiểm thử, quy trình CI và tài liệu. Xem [cách áp dụng và hoàn tác](#vận-hành-và-hoàn-tác) trước khi dùng.

## Mốc kiểm tra trước khi sửa

Khi kiểm tra ban đầu, không có web hoặc Ollama nghe ở hai cổng mặc định. Có thể xác định **bản sẽ mở** từ launcher, không thể suy ra phiên đã mở trước đó. `start_assistant.bat` dùng Python 3.12.16 và `app/app.py` trong cây hiện tại. Changelog chỉ đến v2.17.2-dev, tiêu đề cũ còn 2.16.0-dev. Bản thử đồng bộ lại tiêu đề, chưa gắn bản phát hành.

| Nguồn | Kết quả tại thời điểm đối chiếu |
|---|---|
| Thư mục làm việc | `feat/v2.16` ở `9e0670e`, 17 tệp đã theo dõi có sửa và 14 tệp chưa theo dõi. Cả 31 thay đổi có trước đợt bảo trì |
| `main` và `origin/main` lưu ở máy | `3dcf56c`, ít hơn HEAD 11 commit. Bản ghi remote tại máy đã cũ |
| GitHub | [main b06b25a](https://github.com/pnbtran/Lecture_assistant/commit/b06b25ad1e8751e316d682ddb836044981ff7e62) sau [merge 34a85fb](https://github.com/pnbtran/Lecture_assistant/commit/34a85fb53a844879b2b90411ac1fb6d6c6c9e97b). Commit mới nhất đổi Pillow 13.0.0 thành 13.1.0 trong lock. Nhánh feat/v2.16 trên GitHub cùng `9e0670e`, sau main 2 commit |
| `docs/v2.16-review`, `docs/v2.16-security` | So với HEAD, nhánh review hơn 2. Nhánh security có 1 commit riêng và thiếu 2 |
| `feat/v2.16-math`, `feat/v2.16-cards` | Math trùng HEAD, cards thiếu 1 commit |
| `refactor/scripts-layout` | Có 1 commit riêng và thiếu 11 so với HEAD |
| Các nhánh cũ | `feat/lecture-log`, `feat/study-quiz`, `feat/study-tab`, `feat/ui-reader`, `fix/v2.10` và `update-v2.9` đều là tổ tiên của HEAD. Worktree phụ ở `1db086f` |

Đã đối chiếu GitHub qua giao diện web do `git ls-remote` lỗi phân giải tên miền trong shell. Chưa fetch, hợp nhất, sửa lock, tạo commit hay đẩy lên GitHub. Clone từ GitHub chưa tái tạo được cây đang dùng. Trước khi công bố cần kiểm tra riêng 14 tệp chưa theo dõi, nhất là module và kiểm thử được import.

Mốc 91 tệp từ `git ls-files -co --exclude-standard`. SHA-256 của chuỗi tên đường dẫn tương đối UTF-8 theo thứ tự sắp xếp, mỗi tên nối với SHA-256 nhị phân của tệp, là `f86d19ff59d87f785d1c180fb9c9db8606a0bc3f79d3a5dbb508833148228f5a`. Gói kiểm tra từng tệp kể cả kiểu xuống dòng.

## Lỗi đã tái hiện và phạm vi sửa

| Rủi ro | Cách xử lý và giới hạn |
|---|---|
| Dùng nhầm phiên bản văn bản | Cache từ điển xét nội dung dù trùng dung lượng và giờ sửa. BM25 xét toàn bộ văn bản theo thứ tự, kể cả sau ký tự 200. Tính lại cảnh báo dịch theo cả nguồn và đích. Làm mới kiểm chứng thẻ khi bản sửa thay đổi |
| Tóm tắt gắn nhầm hoặc bị ghi dở | Khóa theo đoạn, câu lệnh, model và cấu hình. Lưu tiến độ riêng, giữ bản tốt đến lúc thay thành công. Khi phát hiện nguồn hết hạn thì bỏ qua tóm tắt lúc đọc hoặc lập lại chỉ mục, vẫn giữ bộ thẻ đã lưu |
| Nối nhầm file hoặc báo thành công giả | Đối chiếu hash audio và số đoạn cho bản mới. Chặn thiếu segments, đổi nguồn và mốc vượt thời lượng. Lỗi một bài vẫn cho bài khác chạy, báo lỗi cuối lượt. CLI trả mã khác 0 khi lỗi đầu vào hoặc xử lý thất bại |
| Hai tiến trình cùng xử lý | Khóa hệ điều hành tự nhả sau khi tiến trình chết. Tự động chỉ nhận danh sách bài đủ điều kiện. Không tự xóa `.auto.lock`. CLI riêng cần chạy khi web và watcher đã dừng |
| Chỉ mục hoặc dữ liệu nhiệm vụ không đồng nhất | Hoàn tất `index.commit` trước khi đọc, dừng nếu tệp bị khóa. Yêu cầu lập lại chỉ mục khi model nhúng đổi. Từ chối cơ sở dữ liệu có phiên bản mới hơn trước khi tạo bảng |
| Dấu, đơn vị, số mũ, công thức | Đối chiếu `−25 кН` với `−25000 N`, cảnh báo `+25 kN` hay `−25 N`. Tránh trích `25` từ `0,25`. Phân biệt đổi dấu, mẫu số, số mũ. Cảnh báo để người đọc xem lại, không sửa tự động |
| Chứng cứ cho câu trả lời | Kiểm tra đúng đoạn chứa câu trích trong các nguồn được dẫn. Không mượn số ở nguồn khác. Tóm tắt chỉ được đối chiếu với lời giảng cùng thư mục, bài và khoảng thời gian. Chưa chứng minh ngữ nghĩa hoặc tính tương đương đại số |
| Bỏ lọt đầu hoặc cuối bài | Xét thêm cửa sổ 10 giây nếu mức hoạt động trung bình dưới 50%. Có thể đánh dấu cả tiếng ồn. Giữ nguyên cấu hình ASR |

Số dòng trước và sau, kể cả dòng trống, tính bằng `splitlines()`. `app.py` từ 2.255 xuống 985, `assignments.py` từ 1.042 xuống 635, `lecture_tool.py` từ 1.403 xuống 1.092 và `rag.py` từ 1.654 xuống 1.460. [Sơ đồ module](ARCHITECTURE.md) chỉ nơi tìm lại các phần đã tách. Hai tệp sau vẫn dài. Đợt này giữ chung luồng xử lý và API hiện tại để giảm rủi ro khi đang có nhiều thay đổi chưa commit.

## Kiểm thử và số đo

| Lượt kiểm tra | Kết quả |
|---|---|
| Trước sửa, Python đang dùng | 321/321 trong 20,218 giây |
| Bản thử, cùng Python | 353/353 trong 16,094 giây |
| Bản thử, venv dựng lại từ 55 wheel | 353/353 trong 18,450 giây |
| Bản thử, môi trường tối thiểu theo workflow | 353/353 trong 16,446 giây |
| Web trên loopback cách ly | Mở trang 200, thiếu phiên 403, nhận phiên 204, dùng lại mã mở 403, HTML và API trạng thái 200. Kiểm cú pháp JavaScript và 9 kiểm tra MathML đạt. Chưa mở launcher trên kho thật |
| Cắt phiên âm giả lập 3 giờ | Ngắt phút 178 và cắt giữa ký tự Nga. Khôi phục đủ 180 đoạn, kết thúc giây 10.800, giữ byte cũ. Từ chối nối âm thanh đã đổi |
| Sao lưu học liệu giả | `app/recovery.py` sao lưu đầy đủ 3, gia tăng 2, phục hồi 4, quay lại 3. Hash khớp, nguồn giữ nguyên. Thời gian phục hồi trong venv dựng lại 13,46 ms. Chưa diễn tập trên bản sao học liệu thật |
| Kiểm tra vận hành gốc | `app/security_check.py` ghi 0 nguy hiểm, 0 cảnh báo, 3 đạt, 4 chưa xác định khi dịch vụ chưa mở. Không coi là chứng nhận an toàn |
| CI và phát hành | Workflow `.github/workflows/tests.yml` cho push, PR và chạy tay, Windows 2025, Python 3.12, quyền đọc. Dùng dữ liệu giả. Máy CI cần tải các gói phụ thuộc. Chưa chạy GitHub Actions, CodeQL hoặc review trên commit phát hành |

Có 32 kiểm thử hồi quy mới trong `tests/test_stabilization.py`. Đã tái hiện lỗi trước khi sửa theo từng nhóm. Bộ cũ bắt được lỗi che mất thẻ khi tóm tắt hết hạn trong quá trình sửa. Đã khắc phục và chạy lại cả ba môi trường. Thời gian toàn bộ kiểm thử chỉ là nhật ký.

### Đo trên GPU thật

Windows, NVIDIA RTX 5050 Laptop, driver 596.36, 8.151 MiB. Whisper `large-v3` CUDA float16, beam 5, VAD, batch 8. VRAM đo theo mẫu toàn GPU gồm cả ứng dụng khác. RAM chỉ tính tiến trình Python, không gồm Ollama. Không có lỗi thiếu bộ nhớ trong các lượt đã chạy.

- 7 đoạn thật, tổng 633 giây, một lượt làm nóng. Trước và sau đều khớp 3/4 cụm đã nghe trong cửa sổ ±5 giây. Không có bản chép tay được duyệt. Không đủ cơ sở tính WER/CER, tỷ lệ bỏ sót hay độ chính xác số liệu. Tổng thời gian chạy đoạn và chấm 18,26 → 19,47 giây, RAM đỉnh 3.142,4 → 3.146,6 MiB, VRAM đỉnh 6.883 → 6.550 MiB, mức nền 1.458 → 1.193 MiB. Mỗi đoạn chỉ đo một lần, không suy ra tăng tốc.
- Đọc 27 bài có mức âm thanh, trong đó 6 bài hơn 90 phút. Có 17 khoảng đầu hoặc cuối đủ dài, số được đánh dấu 13 → 17. Với 27 tóm tắt cũ, 23 qua kiểm tra tương thích và 4 cần rà soát vì lịch sử sửa hoặc thời gian tệp. Chưa ghi lại bài thật.
- Bài dài nhất 7.208,384 giây. Chạy `retranscribe.run_variant` trong RAM, gồm nạp model và giải mã, hết 78,9 giây. 66 đoạn, không đảo thời gian, kết thúc giây 7.152,44 như kết quả máy cũ. SHA-256 nguồn không đổi. RAM đỉnh 3.146,4 MiB. VRAM đỉnh 7.701 MiB, nền 1.706 MiB, chỉ còn 450 MiB ở đỉnh. Đây là thử phiên âm, chưa thử ghi, tóm tắt và lập chỉ mục xuyên suốt một bài thật 3 giờ.
- 55,94 giây cuối có mức hoạt động trung bình 49%. Chạy riêng đoạn cuối có 1 đoạn chữ ở cấu hình thường và 2 đoạn khi bỏ VAD hoặc thêm ngữ cảnh. Cần nghe lại, chưa xác nhận được lời đúng. Tránh chạy đồng thời các tác vụ GPU.

### Chất lượng hỏi đáp

11 câu cục bộ, cùng chỉ mục thật, Ollama qua loopback, `qwen3.5:9b` và `bge-m3`. Dựng BM25 trong RAM để không ghi cache vào thư mục thật. Dữ liệu gồm 10 câu có nguồn, 8 câu chấm được đủ nhóm từ khóa sau khi bỏ nhãn chưa hoàn chỉnh và 1 câu cần báo không tìm thấy.

| Lượt sinh | Nguồn trong 5 đầu | Trong 8 đầu | Dẫn ít nhất một nguồn đúng | Đủ nhóm từ khóa | Báo thiếu thông tin | VRAM đỉnh MiB |
|---|---:|---:|---:|---:|---:|---:|
| Trước sửa | 8/10 | 9/10 | 9/10 | 6/8 | 0/1 | 7.740 |
| Sau sửa, sinh độc lập | 8/10 | 8/10 | 7/10 | 6/8 | 0/1 | 7.687 |
| Đối chiếu chung đầu ra lần 1 | 8/10 | 8/10 | 7/10 | 5/8 | 1/1 | 7.690 |
| Đối chiếu chung đầu ra lần 2, bản cuối | 9/10 | 9/10 | 9/10 | 6/8 | 1/1 | 7.598 |

Hai lượt cuối đều phát lại cùng kết quả sinh và vector cho mã cũ và mới trong từng lượt. Khớp 11/11 về lời gọi model, truy vấn, thứ tự văn bản tìm được, nguồn sử dụng, câu trả lời thô và số nhận định. Ở lần 1, từ trạng thái được hỗ trợ, 3 nhận định chuyển sang hỗ trợ một phần và 2 sang suy diễn. Lần 2 tương ứng 8 và 4. Mức tin cậy thấp hơn cần kiểm tra thủ công. Không thể quy dao động 7–9/10 cho thay đổi mã hoặc coi việc dẫn trúng tên nguồn là chứng minh toàn bộ đáp án. Báo thiếu thông tin được chấm theo mẫu văn bản sẵn có.

### Chi phí kiểm tra bổ sung

Cùng Python đang dùng và dữ liệu giả. Một lượt làm nóng rồi lấy trung vị 5 lượt. Ba dòng đầu đo mỗi lượt 10 lần gọi, chia trung bình. Tệp `checks/measure.py` và `checks/translation_bench.py` trong gói chạy từ gốc bản sao mã tương ứng.

| Phép đo | Trước | Sau |
|---|---:|---:|
| BM25 đã có cache, 1.350 đoạn | 0,0728 ms | 0,0613 ms |
| Đọc bảng thuật ngữ đã dùng | 0,1721 ms | 0,1572 ms |
| Cảnh báo cùng một cặp câu đã đọc | 0,0036 ms | 0,0014 ms |
| Mở lại bài có 1.000 dòng đã dịch | 27,13 ms | 27,24 ms |
| Mở bài dịch lần đầu, 1 lần mỗi bên | 90,99 ms | 274,08 ms |
| RAM đỉnh khi mở bài dịch | 28,10 MiB | 28,90 MiB |
| Dữ liệu dịch lưu trên đĩa | 125.942 B | 125.942 B |
| Cache BM25 trên đĩa | 1.534.118 B | 1.524.487 B |

Đo trung gian khi tính lại cảnh báo mọi lần mất 239,07 ms cho 1.000 dòng đã mở. Cache tối đa 4.096 cặp theo hash hai văn bản đưa trung vị về 27,24 ms. **Lần mở đầu chậm thêm khoảng 183 ms**, vượt mốc rà soát 15% và mới đo một lần. Cần đo lặp trên bài dài trước quyết định phát hành. Với dữ liệu thật, kiểm tra hash audio và làm lại tóm tắt cũ còn có thể tốn thêm thời gian. Chưa có số đo đầu cuối cho hai chi phí này.

## Vận hành và hoàn tác

### Áp dụng bản thử ban đầu (chỉ dùng với đúng mốc cũ)

Gói `LectureAssistant_Maintenance.zip` dùng riêng cho cây đã kiểm tra, không dùng cho bản clone mới. Không giải nén đè lên dự án. Không đưa gói hoặc thư mục sao lưu lên GitHub. Dùng Windows Python 3.12 bằng quyền người dùng thường.

1. Đóng web, watcher và CLI. Sao lưu riêng mã có thay đổi chưa commit. Làm theo [hướng dẫn sao lưu](security/BACKUP_RECOVERY.md) cho học liệu, SQLite và chỉ mục. Thử trên một bản sao độc lập trước khi dùng lâu dài.
2. Mở PowerShell ở thư mục chứa `start_assistant.bat`. Gán `$pkg` bằng đường dẫn tuyệt đối đến ZIP. `check` chỉ đọc, `apply` tự kiểm tra lại. Nếu dừng vì sai mốc, giữ nguyên mọi thay đổi để đối chiếu. Không ép ghi đè.
3. Chỉ thực hiện lệnh tiếp theo khi lệnh trước hoàn tất thành công.

```powershell
$py = $env:RA_PYTHON
if (-not $py) { $py = '..\runtime\python_env\Scripts\python.exe' }
$pkg = Read-Host 'Duong dan day du den LectureAssistant_Maintenance.zip'
& $py -I -B $pkg check
& $py -I -B $pkg apply
& $py -I -B $pkg check
& $py -B -m pip check
& $py -B -m unittest discover -s tests
& $py -B app/recovery.py
```

4. Gói chỉ ghi mã, tài liệu và bản sao mã dưới `_archive/maint-…`. Bản sao này không chứa toàn bộ dự án hoặc dữ liệu. Nếu đang cập nhật bị tắt máy, giữ nguyên `_archive`. Dừng các tiến trình rồi chạy `& $py -I -B $pkg rollback` trong cùng thư mục với cùng ZIP. Lệnh tự từ chối nếu phát hiện tệp đích đã sửa riêng. Khi đó giữ cả hai phiên bản để đối chiếu thủ công. Sau hoàn tác chạy lại `check` và kiểm thử của bản cũ.
5. Đã thử báo lỗi ghi ở lần thay tệp thứ 4 và dừng cưỡng bức tiến trình ở lần thứ 5 trên bản sao. Cả tự hoàn tác và khởi động lại để hoàn tác đều khớp SHA-256 của 91 tệp trước đó. Kiểm tra từ chối khi mã đổi, áp dụng lại thành công, giữ nguyên dữ liệu giả. Không mô phỏng lỗi phần cứng ổ đĩa hoặc hỏng cả kho sao lưu.

### Mở dùng và làm tiếp bài dở

- Mở `start_assistant.bat`. Dùng tab tự mở. Nếu hết phiên, đóng cửa sổ ứng dụng và mở lại. Không cần chạy agent. Kiểm tra cổng 8765 và 11434 bằng `security_check.bat` khi dịch vụ đang hoạt động.
- Sau nâng cấp, **không bấm xử lý toàn kho ngay**. Thao tác thủ công duyệt toàn bộ ghi âm và có thể tạo lại cả 27 tóm tắt cũ thiếu chữ ký. Với một bài thử, dừng watcher và web, để Ollama cục bộ sẵn sàng, chạy `& $py -B app/lecture_tool.py $audio --llm ollama --lang vi` với `$audio` là đường dẫn tới một ghi âm trong thư mục môn của bản sao. Mở lại web, cập nhật chỉ mục và kiểm tra nguồn, mốc cuối, bản sửa, thẻ và nhiệm vụ.
- Bài bị ngắt cần cùng nguồn và cấu hình. Tránh `--force` khi đang phục hồi. Tệp cũ chưa có hash có thể không nhận ra ghi âm đã bị thay cùng tên. Giữ nguồn thay thế dưới tên riêng. Khi báo cáo có sẵn nhưng tóm tắt lỗi, tác vụ tự động có thể bỏ qua, cần chạy lại đúng bài.
- Nếu chỉ mục bị khóa, dừng tiến trình ghi trùng và thử lại, giữ cả marker và các tệp tạm. Nếu bản tốt bị hỏng, phục hồi vào thư mục khác và kiểm tra lại dữ liệu cùng phiên bản tương thích. Hoàn tác mã không hoàn tác dữ liệu mà ứng dụng đã tạo.

### Dựng lại Python ngoại tuyến

`setup.ps1` hiện chủ động dừng. Đã dựng venv thử bằng 55 wheel Windows từ cache tại máy, so với tệp đã cài và RECORD, tạo `local-lock.txt` có hash rồi chạy `pip check`. Đây là bằng chứng tái tạo môi trường tại máy, chưa xác minh độc lập nguồn phát hành wheel. Danh sách này theo lock cục bộ, chưa kiểm tra biến thể Pillow mới trên GitHub.

Giữ riêng thư mục `wheels` và `local-lock.txt` đã kiểm tra cùng bộ cài Python 3.12 x64, driver thích hợp, Ollama, model, cấu hình và bản sao dữ liệu trên phương tiện được bảo vệ. ZIP mã không chứa các thành phần này. Trong PowerShell, từ bản sao dự án, đặt `$kit` là thư mục chứa hai mục trên và `$venv` là đường dẫn chưa tồn tại bên ngoài dự án.

```powershell
if (Test-Path -LiteralPath $venv) { throw 'Chon thu muc moi' }
py -3.12 -m venv $venv
$testPy = Join-Path $venv 'Scripts\python.exe'
& $testPy -m pip --isolated --disable-pip-version-check install --no-index --only-binary=:all: --find-links "$kit\wheels" --require-hashes -r "$kit\local-lock.txt"
& $testPy -m pip check
& $testPy -B -m unittest discover -s tests
& $testPy -B app/recovery.py
```

Kiểm tra `--check-gpu` của `app/lecture_tool.py`, model cục bộ, một bài mẫu và nguồn trích trước khi trỏ `RA_PYTHON` của phiên thử sang môi trường mới. Không thay đổi runtime chung. Xem [cấu hình model](ARCHITECTURE.md).

## Điều kiện nghiệm thu sau Bảo trì II

- [x] Hợp nhất các thay đổi bảo trì vào `main` qua PR #10 và #18.
- [ ] Theo dõi Dependabot #1. Đối chiếu bản vá với phiên bản Pillow đã khóa và kiểm tra cài đặt Windows trước khi nâng cấp.
- [ ] Kiểm tra trên bản sao bằng trình khởi động Windows, trình duyệt và mô hình cục bộ. Kiểm tra CI, CodeQL, nội dung đưa vào Git và review trên đúng commit dự định phát hành.
- [ ] Duyệt bản chép tay có lời xa, nhiễu, dấu âm, số mũ, đơn vị và khoảng cuối. Tính WER/CER, nghe lại cụm chưa khớp và 4 khoảng mới được đánh dấu.
- [ ] Chấm tay từng nhận định và nguồn trong các câu hỏi có đáp án chuẩn, thêm mẫu không đủ dữ liệu vào bộ đánh giá. Chưa coi chỉ báo tự động là xác nhận công thức đúng.
- [ ] Chạy trọn một bài thật tới 3 giờ trên bản sao với checkpoint, mở lại sau gián đoạn, tạo báo cáo và lập chỉ mục. Đo lại lần mở lạnh, VRAM, thời gian, dung lượng và kiểm tra nội dung.
- [ ] So sánh chất lượng các model trên cùng bộ đối chiếu. Thử đổi LLM và model embedding, dựng lại chỉ mục khi cần. Kiểm tra phục hồi từ kho sao lưu độc lập.
- [ ] Rà soát riêng tài liệu bảo mật còn mô tả Claude trên web, CDN và kết nối mạng của công cụ kiểm tra. Không thay đổi chính sách hoặc quyền gửi dữ liệu trong đợt này.
