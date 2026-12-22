# Lecture Assistant 2.13.0-rc.1 · Bản thử nghiệm ngày 21/12/2026

Chỉ thử trong thư mục riêng với dữ liệu giả. Không ghi đè bản đang dùng. Trình cài vẫn bị khóa. Cần runtime Python đã có của dự án. Từ thư mục giải nén, chạy PowerShell như sau.

```powershell
$py = 'D:\research_assistant\runtime\python_env\Scripts\python.exe'
& $py -B -X utf8 -m unittest discover -s tests
& $py -B app/eval.py --help
```

Khi hỏi trên web, chọn lưu trước khi gửi nếu muốn phản hồi. Lịch sử và phản hồi chứa nội dung riêng tư. Chỉ đánh dấu dùng làm câu kiểm thử khi đồng ý tái sử dụng. Lệnh `eval.py candidates --from feedback` lấy phản hồi mới nhất đã đánh dấu. Lệnh `eval.py candidates --from lectures --subject TEN_MON` dùng mô hình tại máy. Câu ứng viên cần duyệt thủ công. Không tự nhập lịch sử.

Dùng `eval.py migrate` để tạo questions_v2.txt rồi chỉ rõ `run --set data/eval/questions_v2.txt --split dev`. Lệnh run mặc định vẫn đọc questions.txt. Kết quả lưu riêng trên máy. So sánh hai lượt cùng điều kiện bằng `eval.py compare prev last`.

Các hướng dẫn cũ bên dưới chỉ áp dụng khi phù hợp với chính sách bảo mật trong docs/security. Chưa nghiệm thu quyền Windows, bản sao lưu độc lập, mô hình thật hoặc Claude thật.

# Trợ lý bài giảng (Lecture Assistant) — ghi âm bài giảng tiếng Nga → văn bản, tóm tắt, hỏi đáp có trích dẫn

## v2.12.2 · Bản thử nghiệm OFFLINE

Mặc định dùng Whisper có sẵn và Ollama tại 127.0.0.1:11434. Không tự tải model hay tự chọn cloud. Xác minh daemon và model nội bộ trước khi sử dụng học liệu thật. Trình cài setup.ps1 đang bị khóa.

Mở bằng start_assistant.bat và dùng tab được mở tự động. Phiên 30 phút, khởi động lại để lấy phiên mới. Chế độ --no-browser chỉ dành cho tác vụ nền. Lần đầu cần bấm **Cập nhật chỉ mục** để tạo index/lecture-v2 riêng, không tự chuyển lịch sử và chỉ mục cũ. Không tìm liên dự án. Công thức trên thẻ ôn thi hiển thị dạng chữ, tiến độ chỉ giữ trong phiên trang. Hãy tạo lại trang ôn thi, bản HTML cũ có thể còn tải CDN.

Xem docs/security/HARDENING_2_12_2.md để biết giới hạn và cách kiểm thử.

### Gọi Claude API có xác nhận

#### Tóm tắt bài giảng riêng tư trên web

1. Đặt bài giảng trong data/lectures theo cấu trúc môn học hiện có. Khởi động lại start_assistant.bat từ môi trường đã thiết lập ANTHROPIC_API_KEY. Không nhập khóa vào trang web.
2. Trong tab tự mở, bấm **Tóm tắt bằng Claude** cạnh **Hỏi**. Chọn một bản ghi, nhập ID model Claude được phép sử dụng và chọn tiếng Việt hoặc tiếng Nga.
3. Chọn **Phiên âm và xem trước**. Whisper large-v3 phải có sẵn trên máy. Nếu máy đang lập chỉ mục hoặc xử lý bài khác, đợi công việc kết thúc rồi thử lại. Chưa có yêu cầu nào gửi tới Claude ở bước này.
4. Đọc hết JSON và kiểm tra quyền chia sẻ. Nếu cần, nhập đúng cụm trong lời giảng rồi chọn **Che và xem lại**. Chỉ nội dung của lần gửi hiện tại được che. Mỗi lần sửa tạo bản xem trước và mã mới.
5. Đánh dấu ô xác nhận quyền chia sẻ, nhập mã sáu chữ số đang hiển thị và bấm **Gửi một lần cho Claude** trong tối đa 120 giây. Mỗi đoạn và lần tổng hợp cuối cần được duyệt riêng. **Hủy và đóng** hoặc Esc trước khi gửi sẽ dừng lượt. Không thể thu hồi phần đã gửi. Dữ liệu rời máy và từng yêu cầu có thể tính phí.
6. Xem kết quả ngay trong hộp thoại hoặc mở summary.txt trong thư mục index/claude-private được hiển thị. Các phần đã hoàn tất và bản phiên âm vẫn ở trên máy nếu dừng. Nếu mở lại tác vụ, ứng dụng tạo thư mục mới và cần duyệt lại từng yêu cầu.

Không có thao tác tự gửi sau khi mở web, đăng nhập, chọn tệp, hết giờ hoặc mất kết nối. Không dùng nhãn public cho bài riêng tư. [Biên bản kiểm thử web](docs/security/CLAUDE_WEB_REPORT.md).

#### Tệp công khai hoặc giả lập qua CLI

Mặc định auto vẫn chỉ dùng Ollama. Web, watcher và các tệp BAT không tự chọn Claude. Với **một tệp công khai có quyền chia sẻ hoặc giả lập**, mở PowerShell tương tác tại gốc dự án. Dùng khóa ANTHROPIC_API_KEY đã thiết lập và thay tên tệp, model bằng giá trị của bạn. Không nhập khóa vào lệnh hoặc báo cáo.

~~~powershell
& ..\runtime\python_env\Scripts\python.exe -B -X utf8 app\lecture_tool.py "C:\PublicSamples\demo.wav" --llm claude --claude-data public --llm-model "claude-REPLACE"
~~~

Thay toàn bộ claude-REPLACE bằng ID model thật. Dùng --claude-data synthetic với mẫu giả. Chỉ dùng tệp đơn trên ổ cố định ngoài cây research_assistant. Không nhận thư mục, bảng thuật ngữ hay prompt riêng. Kết quả ghi ở index/claude-public theo thư mục mới từng lần. Whisper phiên âm tại máy, sau đó màn hình hiện toàn bộ nội dung dự kiến gửi tới api.anthropic.com/v1/messages. Đọc kỹ và nhập mã GUI hiện trên màn hình trong 120 giây để duyệt **mỗi** yêu cầu. Enter để hủy. Một bài có thể tạo nhiều yêu cầu tính phí. Không lưu lựa chọn qua lần gửi kế tiếp.

#### Một bài giảng riêng tư qua CLI

Mở PowerShell tương tác ở gốc Lecture Assistant. Dùng khóa ANTHROPIC_API_KEY đã thiết lập, không đưa khóa vào lệnh. Thay đường dẫn mẫu bằng **một tệp** trong data/lectures và thay toàn bộ ID model mẫu bằng model Claude mà tài khoản được phép dùng.

~~~powershell
& ..\runtime\python_env\Scripts\python.exe -B -X utf8 app\lecture_tool.py ".\data\lectures\MonHoc\Bai01.m4a" --llm claude --claude-data private --llm-model "ID-MODEL-CLAUDE" --lang vi
~~~

1. Whisper phiên âm tại máy. Không dùng thư mục, liên kết, tham số --subject, --terms, --prompt hoặc --force. Mỗi lượt có thư mục riêng trong index/claude-private, không dùng lại lịch sử. Đầu ra --out không thay đổi vị trí này.
2. Kiểm tra quyền chia sẻ với Anthropic. Đọc toàn bộ JSON trên terminal. Tên môn và tên tệp không được thêm vào prompt. Tên người nói và thông tin riêng có thể nằm ngay trong lời giảng.
3. Nhập CHE rồi nhập đúng cụm cần ẩn. Ứng dụng thay mọi lần xuất hiện trong yêu cầu hiện tại, hiển thị lại nội dung và cấp mã mới. Lặp lại nếu cần. Bản phiên âm tại máy và các yêu cầu khác không tự được che.
4. Chỉ khi đồng ý mới nhập GUI cùng mã hiển thị trong 120 giây. Enter hoặc Esc hủy. Không gửi khi im lặng hoặc sai mã. Mỗi đoạn và phần tổng hợp đều cần duyệt riêng. Mỗi yêu cầu có thể tính phí. Không thể thu hồi yêu cầu đã gửi.
5. Mở summary.txt ở thư mục đã in. Các tệp part-*.txt đã hoàn tất được giữ lại nếu dừng. Chạy lại tạo lượt mới, có thể lặp chi phí nếu duyệt lại. Không dùng máy hoặc terminal dùng chung khi xem trước.

Xem [chính sách](docs/security/SECURITY_POLICY.md) và [biên bản kiểm thử](docs/security/CLAUDE_PRIVATE_REPORT.md). Nếu chưa rõ quyền chia sẻ, giữ auto hoặc dùng --llm none. Không gắn nhãn public hay synthetic cho dữ liệu riêng tư.

**Phạm vi:** chỉ tài liệu **môn học** (ghi âm, ảnh chụp bảng, slide, đề bài, giáo trình). Bài báo, luận văn cũ và
`Tran_tong_quan.xlsx` thuộc **trợ lý luận văn** (`..\thesis_assistant`), không đưa vào đây.

```
audio bài giảng ──► lecture_tool.py ──► sửa thuật ngữ (glossary) ──► bản chép + tóm tắt + từ khóa (lecture_out)
ảnh chụp bảng ────► boards.py ──► gắn mốc thời gian (+ đọc chữ, tuỳ chọn)
PDF / ghi chú môn học ──┐
bản chép + tóm tắt ─────┼─► rag.py index ──► chỉ mục (index)
ảnh bảng đã đọc chữ ────┘
câu hỏi ──► app.py (web) hoặc rag.py ask ──► câu trả lời có nguồn [n] ──► kiểm tra chéo có câu gốc
bộ câu hỏi có đáp án ──► eval.py ──► điểm, so với lần trước
```

---

## 1. Dùng hằng ngày

### Mở trợ lý
Bấm đúp **`D:\research_assistant\lecture_assistant\start_assistant.bat`** (nên tạo lối tắt ra Desktop).
Trình duyệt mở `http://127.0.0.1:8765`. Đóng cửa sổ đen để tắt. Trang chỉ mở được trên chính máy này.

### Chia theo môn
Mỗi môn **một thư mục con** (tên tùy bạn, nên ngắn), dùng **cùng tên** ở mọi chỗ:
```
data\lectures\динамика\27.11 динамика.m4a        audio gốc
data\boards\динамика\27.11 динамика\*.jpg       ảnh chụp bảng của buổi đó (thư mục = tên file ghi âm)
data\papers\динамика\Конспект_лекций.pdf         PDF môn học
data\notes\динамика\đề_РГР.md                    ghi chú, đề bài
data\glossary\динамика.txt                       thuật ngữ đúng + lỗi nhận dạng hay gặp
```
- Kết quả tự vào `data\lecture_out\<môn>\<bài>\`; trên web chọn **Môn** để chỉ tìm trong môn đó.
- Tên môn đầy đủ (tiếng Nga) cho bản tóm tắt: `data\subjects.json`, vd.
  `{"стромех": "Строительная механика", "динамика": "Динамика сооружений"}`. Không khai báo thì dùng tên thư mục.
- Thư mục tên `bench`, `test_…` hoặc bắt đầu bằng `_` không được đưa vào chỉ mục.

### Đặt tên file ghi âm
Bắt đầu bằng **ngày**: `27.11 динамика.m4a`, `16-10-лек6-стромех.m4a`, `1610 динамика.m4a` đều được.
Trợ lý dùng ngày để hiểu “buổi tới”, “bài gần nhất”. Tên không có ngày (`динамика-лек5`) thì trợ lý không biết bài đó học hôm nào.
Không để **hai bản của cùng một buổi** (vd. `09.10 лк Динамика` và `09.10 лк Динамика (1)`) — câu trả lời sẽ trích trùng.
Khi cập nhật chỉ mục, trợ lý tự báo nếu thấy hai bài trùng nội dung.

### Thêm bài giảng mới
1. Chép file ghi âm vào `data\lectures\<môn>\`.
2. Trên web bấm **“Xử lý bài giảng mới”**. Mỗi bài 1h30 mất ~7 phút (phiên âm ~1,5 phút + tóm tắt ~5 phút),
   xong tự cập nhật chỉ mục. Ollama phải đang chạy (start_assistant.bat tự bật); nếu không, bài chỉ được phiên âm,
   chưa tóm tắt — chạy lại sau là được, phần phiên âm không phải làm lại.

### Ảnh chụp bảng
Công thức thầy viết trên bảng **không có trong audio** — nên chụp ảnh mỗi khi thầy viết xong một phần.
1. Chép ảnh của buổi học vào `data\boards\<môn>\<tên bài>\` (tên bài = tên file ghi âm, không đuôi).
2. Bấm **“Cập nhật chỉ mục”**. Ảnh được gắn mốc thời gian (giờ chụp − giờ bắt đầu ghi âm) và **hiện ngay dưới
   đoạn bài giảng cùng thời điểm** trong phần Nguồn.
- Giờ chụp lấy từ EXIF hoặc tên file kiểu `20261127_103500.jpg` (camera Samsung). Giờ bắt đầu ghi âm đọc trong file m4a.
  Nếu báo “không biết giờ bắt đầu” hoặc ảnh lệch chỗ: tạo `start.txt` trong thư mục ảnh, ghi giờ bắt đầu ghi âm, vd `10:02`.
- Đọc chữ trên ảnh (thử nghiệm, chậm, chữ viết tay có thể sai): `& $env:RA_PYTHON boards.py --ocr`.
  Ảnh đã đọc chữ thì cũng được tìm kiếm và trích dẫn như một nguồn.
- Khi tải ảnh qua Google Drive: tải **bản gốc** (giữ EXIF). Ảnh HEIC chưa đọc được — chụp JPG.

### Sửa thuật ngữ (glossary)
Whisper hay nghe sai thuật ngữ (“вагонную массу” = погонную, “огранжа” = Лагранжа) và lỗi đó lan sang tóm tắt, câu trả lời.
Ghi vào `data\glossary\<môn>.txt` (dùng chung cho mọi môn: `_chung.txt`):
```
собственная частота            thuật ngữ đúng: từ lạ gần giống sẽ tự sửa (огранжа -> Лагранжа)
вагонн* => погонн*             sửa cố định; * = giữ đuôi biến cách (вагонную -> погонную)
Берну Лейлера => Бернулли–Эйлера
```
- Bản ghi gốc `.segments.jsonl` **không bị sửa**. Mỗi chỗ sửa ghi vào `<bài>.corrections.tsv` — mở ra xem có sửa nhầm không.
- Sửa glossary xong: bấm **“Cập nhật chỉ mục”** (các bài của môn đó được làm lại chỉ mục). Muốn bản chép `.transcript.txt`
  cũng được sửa: bấm **“Xử lý bài giảng mới”** (bài đã xong không phiên âm lại, chỉ viết lại bản chép).
- Mỗi lần thấy một lỗi nhận dạng lặp lại, thêm một dòng. Đây là cách cải thiện chất lượng rẻ nhất.

### Thêm tài liệu môn học (PDF, ghi chú)
- PDF → `data\papers\<môn>\` · ghi chú `.md/.txt`, bảng `.xlsx/.csv` → `data\notes\<môn>\`
- Bấm **“Cập nhật chỉ mục”**. Chỉ tài liệu mới/đã sửa được xử lý lại.
- PDF dạng scan (ảnh, không có chữ) sẽ bị báo “trang không có chữ” — chưa có OCR cho PDF.

### Phân tích đề / bài giải (nối từng bước với bài giảng)
Dùng khi có một file đề, hướng dẫn hoặc bài giải mẫu chia theo mục đánh số (3.1, 3.2 …).
1. Chép file vào `data\papers\<môn>\`, **đặt tên có chữ** (vd `Задание_3.7.pdf`, đừng để `3.7.pdf` — trợ lý sẽ hiểu nhầm là ngày 3/7). Bấm “Cập nhật chỉ mục”.
2. Trên web: chọn **Môn**, chọn file ở ô **“Chỉ tìm trong”**, bấm **“Phân tích đề”**.
3. Mỗi mục của file thành một thẻ: *Yêu cầu* (lấy từ chính file) → *thầy giảng ở buổi nào, phút nào, dạy thế nào* (có [n], nút “Nghe”, ảnh bảng).
   Nếu bài giảng chưa nói về bước đó, thẻ ghi rõ “Bài giảng đã xử lý chưa nói rõ về bước này”.
- Mỗi bước ~20–30 s (có kiểm tra chéo: câu nào nguồn không xác nhận sẽ bị tô đỏ/vàng — câu bịa thêm từ "kiến thức chung" sẽ lộ ra ở đây).
- Kết quả lưu thành file đọc lại được: `index\tasks\<tên file>.md`.
- Dòng lệnh: `& $env:RA_PYTHON rag.py task Задание_3.7` (mặc định có kiểm tra chéo và **chỉ giữ câu có nguồn xác nhận**; `--all` để xem cả câu bị bỏ, `--no-check` để nhanh hơn, `--docs` để tìm cả trong PDF khác).
- File không có mục đánh số: Qwen tự tách thành các bước. Công thức trong PDF (ma trận, chỉ số dưới) đọc được một phần — hình vẽ thì không.

### Đọc câu trả lời
- Câu trả lời hiện ra **trước**; phần **kiểm tra chéo** chạy tiếp rồi tô màu — không phải chờ cả hai mới đọc được.
- Số **[n]** → bấm để xem đoạn nguồn. **“Nghe từ hh:mm:ss”** phát audio từ ~3 giây trước chỗ thầy nói;
  **“Mở trang”** mở PDF đúng trang; ảnh bảng chụp lúc đó hiện ngay dưới đoạn nguồn.
- **Kiểm tra chéo**: model đối chiếu từng câu với đúng nguồn được trích và phải **chép ra câu gốc tiếng Nga** làm bằng chứng.
  Code kiểm tra câu gốc đó có thật trong nguồn không — model không “gật đầu cho qua” được nữa.
  - không tô màu = có nguồn xác nhận (bấm “Xem câu gốc trong nguồn” để đọc câu tiếng Nga tương ứng)
  - nền vàng = chỉ đúng một phần, hoặc **không dẫn được câu gốc**
  - nền đỏ = nguồn không nói điều này / không trích nguồn / đúng nguồn nhưng nói về việc khác
- Dưới câu trả lời có thời gian từng bước (dịch câu hỏi · tìm · trả lời · kiểm tra chéo) — để biết chậm ở đâu.
- Mặc định không lưu hội thoại. Chọn lưu trên web hoặc dùng --save để ghi index/lecture-v2/lecture_history.jsonl. eval.py init tạo mẫu riêng.

> **Kiểm tra chéo không bắt được mọi lỗi.** Có câu gốc chỉ chứng tỏ nguồn có nói điều gần như vậy; câu trả lời vẫn có thể
> *ghép nhầm khái niệm giữa hai bài*. Với công thức, số liệu, hạn nộp, yêu cầu kiểm tra: luôn bấm “Nghe” để xác nhận.

---

### Mới ở v2.12
- **Ghi âm mới tự xử lý:** chép file vào `data\lectures\<môn>\` là xong — khi web đang mở (ô *tự xử lý ghi âm mới* bật sẵn)
  khoảng 2 phút sau app tự phiên âm, tóm tắt, cập nhật chỉ mục. Không mở web thì bấm đúp `tu_dong_phien_am.bat`.
- **Ôn thi:** chọn môn ở ô *Môn* → bấm *Tạo bộ ôn thi* → `data\exam\<môn>_on_thi.html` (thẻ lật; gửi file sang điện thoại
  để ôn), `<môn>_on_thi.tsv` (Anki → File → Import). Có danh sách câu hỏi thi của thầy: chép vào `data\exam\<môn>.txt`
  (mỗi dòng một câu) rồi bấm lại — mỗi câu được trả lời kèm phút bài giảng.
- **Gợi ý thuật ngữ:** sau mỗi bài, xem `data\glossary\<môn>.goi_y.txt` — đổi `?` thành `+` ở dòng đúng rồi chạy
  `goi_y_thuat_ngu.bat accept <môn>` (PowerShell: `.\goi_y_thuat_ngu.bat accept динамика`), rồi *Cập nhật chỉ mục*.

## 2. Dòng lệnh (PowerShell)

`$env:RA_PYTHON` = Python của dự án (`runtime\python_env\Scripts\python.exe`), do `setup.ps1` đặt sẵn.
Các lệnh chạy **trong thư mục `app`**:
```powershell
cd D:\research_assistant\lecture_assistant\app
```
Mỗi dòng là **một** lệnh — dán và Enter từng dòng.

```powershell
# phiên âm + tóm tắt mọi bài trong thư mục (bài đã xong tự bỏ qua)
& $env:RA_PYTHON lecture_tool.py D:\research_assistant\lecture_assistant\data\lectures --lang vi --llm ollama

# ảnh chụp bảng: gắn mốc thời gian (+ đọc chữ)
& $env:RA_PYTHON boards.py
& $env:RA_PYTHON boards.py --ocr

# chỉ mục + hỏi đáp
& $env:RA_PYTHON rag.py index
& $env:RA_PYTHON rag.py ask "Điều kiện biên tự nhiên là gì?" -v
& $env:RA_PYTHON rag.py ask "Как проверить равновесие узла?" --doc пр3 --lang ru
& $env:RA_PYTHON rag.py chat            # hỏi liên tục; "@лек7 câu hỏi" = chỉ tìm trong bài 7; q = thoát
& $env:RA_PYTHON rag.py sources         # chỉ mục đang có gì

# chấm điểm (mục 3)
& $env:RA_PYTHON eval.py run --fast
& $env:RA_PYTHON eval.py run
& $env:RA_PYTHON eval.py compare

# giao diện web (giống start_assistant.bat)
& $env:RA_PYTHON app.py
```

| Tùy chọn | Ý nghĩa |
|---|---|
| `lecture_tool.py … --force` | làm lại từ đầu cả phiên âm lẫn tóm tắt |
| `lecture_tool.py … --lang ru` | tóm tắt bằng tiếng Nga đơn giản |
| `rag.py ask … -v` | in thêm câu gốc tiếng Nga cho từng câu + thời gian từng bước |
| `rag.py ask … --strict` | tự bỏ các câu nguồn không xác nhận |
| `rag.py ask … --second` | thêm câu trả lời độc lập của Gemma |
| `rag.py ask … --no-check` | bỏ kiểm tra chéo (nhanh hơn) |
| `rag.py ask … --verify-model gemma3:4b` | kiểm tra chéo bằng model khác (để so sánh) |
| `rag.py ask … --only pdf,table,board` | chỉ tìm trong PDF, bảng, ảnh bảng |
| `rag.py ask … --mon стромех` | chỉ tìm trong một môn |
| `rag.py index --rebuild` | xây lại toàn bộ chỉ mục |

Chỉ tóm tắt lại một bài (không phiên âm lại): xóa `<bài>.summary.json` trong `data\lecture_out\<môn>\<bài>\` rồi chạy lại lệnh phiên âm + tóm tắt.

---

## 3. Chấm điểm — biết sửa đổi có hiệu quả không

Cảm giác “chưa ổn” không sửa được; con số thì sửa được. `eval.py` chạy một bộ câu hỏi **có đáp án** và chấm:

| Chỉ số | Ý nghĩa |
|---|---|
| tìm ra đoạn đúng / MRR | phần tìm kiếm có lấy được đoạn thầy nói về điều đó không, xếp thứ mấy |
| trích đúng đoạn | câu trả lời có trích đúng đoạn đó không |
| đủ ý bắt buộc | câu trả lời có các ý phải có (dòng MUST) |
| câu bẫy | câu hỏi về điều tài liệu KHÔNG có — trợ lý phải nói “không tìm thấy”, không bịa |
| câu được xác nhận / bị gắn ⚠ / không dẫn được câu gốc | kết quả kiểm tra chéo |
| giây / câu | tốc độ |

Bộ câu hỏi: `data\eval\questions.txt` (định dạng ghi ở đầu file và đầu `app\eval.py`). Đã có sẵn 7 câu cho bài 27.11 динамика
và 4 câu стромех lấy từ lịch sử hỏi (cần kiểm tra lại SOURCE và điền MUST). Nên nâng lên 15–25 câu, **lấy từ những lần trợ lý trả lời sai**.

Quy trình mỗi khi đổi một thứ (glossary, model, prompt, cấu hình tìm kiếm):
1. `eval.py run --fast` (chỉ chấm phần tìm, nhanh) và/hoặc `eval.py run` (đủ: trả lời + kiểm tra chéo từng câu, lâu hơn).
2. Màn hình in từng chỉ số kèm **“tốt hơn / KÉM hơn”** so với lần chạy trước. `eval.py compare` xem cả lịch sử.
3. Kém hơn thì hoàn tác.

Ví dụ so model kiểm tra chéo: `eval.py run --tag qwen` rồi `eval.py run --tag gemma --verify-model gemma3:4b`.

### Từ v2.13: chỉ số đầy đủ, tập dev/test, phản hồi, so sánh có khoảng tin cậy
```powershell
& $env:RA_PYTHON eval.py migrate                       # một lần: tạo data\eval\questions_v2.txt (file cũ giữ nguyên)
& $env:RA_PYTHON eval.py run --fast --split dev --tag thu-nghiem
& $env:RA_PYTHON eval.py run --split test --tag chot   # chỉ khi đã chọn xong cấu hình
& $env:RA_PYTHON eval.py compare prev last             # chênh lệch + khoảng tin cậy 95 %; chứa 0 = chưa rõ
& $env:RA_PYTHON eval.py candidates --from history,feedback      # câu ỨNG VIÊN ra file mới, chờ bạn duyệt
& $env:RA_PYTHON eval.py candidates --from lectures --mon динамика   # model cục bộ đề xuất câu từ bản phiên âm
& $env:RA_PYTHON -m unittest discover -s ..\tests     # kiểm thử tự động (không cần Ollama)
```
- Mỗi chỉ số in kèm nhóm **[tự động] / [LLM chấm] / [người dùng]** — số do LLM chấm chỉ dùng để so tương đối.
- Câu `STATUS: pending_review` **không được chấm**: sửa SOURCE/MUST rồi đổi thành `verified`. Định dạng: đầu `app\evalset.py`.
- Dưới mỗi câu trả lời trên web có hàng **Phản hồi** (Chính xác / Sai nội dung / Sai nguồn / Dịch sai / Sai công thức /
  Thiếu thông tin / Nhập đáp án đúng). Tick “dùng làm câu kiểm thử” để câu đó thành ứng viên. Lưu ở `data\feedback\`.
- Chi tiết định nghĩa và tiêu chí chấp nhận: `docs\EVALUATION_PLAN.md`.

---

### Từ v2.14: thử cấu hình tìm kiếm (mặc định KHÔNG đổi)
```powershell
& $env:RA_PYTHON eval.py ablate --set ..\data\eval\questions_v2.txt --split dev     # so các preset trên cùng truy vấn
$env:RAG_RETRIEVAL_PRESET = "parent90"     # dùng thử một preset cho phiên PowerShell này; bỏ biến = quay lại baseline
```
- Web: ô *Từ ngày / đến / Loại nguồn* để giới hạn nguồn. Tài liệu không có ngày bị loại khi lọc theo ngày.
- Kiểm tra chéo hiện 5 mức: có nguồn gốc xác nhận · đúng một phần · suy luận / chỉ có tóm tắt máy · nguồn nói ngược lại · không có trong nguồn.
- Reranker (tuỳ chọn): đặt model ONNX đã duyệt vào một thư mục, `$env:RAG_RERANK_DIR = "<thư mục>"`, preset `rerank`. Không tự tải.

### Từ v2.15: Nhiệm vụ học tập (yêu cầu của thầy)
- Tab **Nhiệm vụ học tập** trên web, hoặc dòng lệnh:
```powershell
& $env:RA_PYTHON assignments.py dates      # ngày từng bài + bài có ngày mâu thuẫn (tên file ≠ ghi âm)
& $env:RA_PYTHON assignments.py scan       # quét mọi bài đã phiên âm (luật, vài giây, không gọi model)
& $env:RA_PYTHON assignments.py list --open
& $env:RA_PYTHON assignments.py export --md --ics    # file mới trong data\assignments\exports
& $env:RA_PYTHON assignments.py eval       # P / R / F1 trên các bài bạn đã duyệt xong
```
- Mọi phát hiện là **gợi ý** (chưa xác nhận) cho tới khi bạn bấm *Xác nhận*. Hạn chỉ được quy đổi từ **ngày bài giảng**;
  bài có ngày mâu thuẫn hoặc không rõ ngày thì giữ nguyên câu gốc («до пятницы») và ghi lý do.
- Khai ngày đúng khi tên file và ghi âm lệch: `data\lecture_dates.json` → `{"11.11 мех": "2026-11-11"}`.
- Muốn “к следующему занятию” thành ngày: `data\schedule.json` → `{"динамика": {"weekdays": [4]}}` (0 = thứ Hai).
- Không tự gửi email, không tự thêm vào lịch nào, không tự đánh dấu hoàn thành.

## 4. Thư mục trên ổ D

```
D:\research_assistant\
  Ollama\                 chương trình Ollama (cài sẵn từ trước, dùng chung) — không lên GitHub
  runtime\                DÙNG CHUNG với trợ lý luận văn, không lên GitHub
    python_env\           môi trường Python (faster-whisper, pymorphy3, pillow, …)
    ollama_models\        model Ollama (qwen3.5:9b, gemma3:4b, bge-m3) — biến OLLAMA_MODELS trỏ vào đây
    whisper_models\       model Whisper (large-v3, large-v3-turbo)
    hf_cache\  pip_cache\  downloads\
  lecture_assistant\      ← DỰ ÁN NÀY (repo GitHub)
    start_assistant.bat  phien_am.bat  security_check.bat  setup.ps1  requirements.txt  requirements-lock.txt  README.md
    app\                  code: lecture_tool.py, rag.py, app.py, boards.py, eval.py, bench.py, security_check.py
    data\lectures\<môn>\   audio gốc                       (không lên GitHub)
    data\lecture_out\<môn>\<bài>\  .report.md (đọc cái này), .transcript.txt, .srt, .summary.json,
                           .corrections.tsv (chỗ đã sửa thuật ngữ), .boards.json (ảnh bảng)
    data\boards\<môn>\<bài>\  ảnh chụp bảng
    data\papers\  data\notes\  PDF, ghi chú môn học
    data\glossary\        thuật ngữ đúng + lỗi nhận dạng theo môn
    data\eval\            bộ câu hỏi chấm điểm + kết quả các lần chạy
    data\subjects.json     tên thư mục môn -> tên môn tiếng Nga (tùy chọn)
    index\lecture-v2\     chỉ mục và lịch sử tự chọn
  thesis_assistant\       trợ lý luận văn (repo riêng)
```

**Sao lưu**: `lecture_assistant\data\` và `lecture_assistant\index\` là dữ liệu của bạn. Giữ riêng bản runtime đã xác minh.

---

## 5. Cấu hình đã chọn (và vì sao)

| Thành phần | Cấu hình | Lý do |
|---|---|---|
| Phiên âm | Whisper `large-v3`, float16 trên RTX 5050, chạy **theo lô** | Ít mất chữ nhất: ~424 ký tự/phút so với ~210 của cấu hình ban đầu (đo trên 16-10-лек6) |
| Tiền xử lý | lọc nhấn cao tần | Ghi âm từ chỗ ngồi bị “đục”, mất phụ âm |
| Gợi ý thuật ngữ cho Whisper | **tắt**; thay bằng **glossary sửa sau phiên âm** | Whisper hay chép lại nguyên câu gợi ý vào bản chép |
| VAD | ngưỡng 0,25, giữ đoạn kém tự tin | Không bỏ lời nói nhỏ |
| Tóm tắt | `qwen3.5:9b`, tắt “suy nghĩ”, ngữ cảnh 8k | Vừa 8 GB VRAM, ~25–35 s mỗi phần 10 phút |
| Tìm kiếm | `bge-m3` (nghĩa, hiểu cả Việt–Nga) + BM25 (từ khoá) | Câu hỏi tiếng Việt tìm được lời giảng tiếng Nga |
| Nhúng câu hỏi | `bge-m3` trên **CPU**, 2 model được nạp cùng lúc | Qwen nằm yên trên GPU, không phải nạp lại sau bước tìm |
| Câu hỏi tiếng Nga | bỏ bước Qwen dịch câu hỏi | Đỡ một lần gọi model |
| Kiểm tra chéo | `qwen3.5:9b`, **bắt buộc dẫn câu gốc**, chạy sau khi đã hiện câu trả lời | Eval 01/12 (11 câu): Qwen dẫn được câu gốc cho ~70% số câu, `gemma3:4b` chỉ ~12%; không phải đổi model nên nhanh hơn ~30% (17 s so với 24 s/câu). Tự kiểm tra bài mình là điểm yếu, nhưng mọi xác nhận đều phải có câu gốc thật trong nguồn |
| Ý kiến thứ hai | `gemma3:4b` (khác họ với Qwen) | Khi cần so một câu trả lời độc lập |

`bench.py` dùng để so sánh lại các cấu hình Whisper trên một bài mới:
`& $env:RA_PYTHON bench.py "D:\…\bai.m4a" --with-large`.

---

## 6. Ghi âm tốt hơn (quan trọng hơn mọi tinh chỉnh phần mềm)

- Điện thoại đặt trên bàn, **đầu có micro (cạnh dưới) hướng về bảng**, kê cao lên hộp bút; xa laptop; ngồi gần hơn khi có thể.
- App ghi âm Samsung: chất lượng **Cao 256 kbps 48 kHz**; bật **chặn cuộc gọi khi đang ghi âm**.
- **Chụp ảnh bảng** sau mỗi lần thầy viết xong — rồi chép vào `data\boards\<môn>\<bài>\` (mục 1).
- Chuyển file qua Google Drive / cáp (không gửi qua Zalo/Telegram dạng tin nhắn thoại — bị nén).

---

## 7. An toàn

- security_check.bat chỉ kiểm tra quyền chạy, cổng và biến môi trường cục bộ. Không tra cứu CVE, không ghi thử hoặc xuất báo cáo.
- Không dùng Administrator, không mở LAN. Không cài gói từ lock thiếu hash hoặc thay đổi runtime chung.
- Kiểm thử ngoại tuyến từ gốc dự án bằng Python của dự án với tham số -I -B -X utf8 tests/test_security.py.
- Không chia sẻ `data\` và `index\` (có bản chép bài giảng, tên người khác, lịch sử hỏi).

## 8. Sự cố thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| “Không kết nối được Ollama” | Đóng cửa sổ đen, mở lại `start_assistant.bat` (tự bật Ollama) |
| Bài mới chỉ có phiên âm, report ghi “Chưa có tóm tắt” | Lúc xử lý Ollama chưa chạy. Mở `start_assistant.bat`, bấm “Xử lý bài giảng mới” lại |
| PowerShell đứng yên, tiêu đề có chữ **Select** | Bấm vào cửa sổ, nhấn **Esc**. Đừng bấm chuột vào cửa sổ khi đang chạy |
| `The term '…' is not recognized` / `invalid choice` | Hai lệnh bị dán dính, hoặc chưa `cd` vào thư mục `app` — dán từng dòng một |
| Bản phiên âm báo “khá THƯA” | Nghe lại đoạn đó: giờ làm bài/kiểm tra/nghỉ thì bình thường; nếu thầy có giảng → kiểm tra cách đặt điện thoại, hoặc thử `--vad-threshold 0.15 --force` |
| Glossary sửa nhầm một từ | Mở `<bài>.corrections.tsv` xem dòng nào gây ra, sửa/xoá dòng đó trong glossary, cập nhật chỉ mục |
| Ảnh bảng không hiện / hiện sai chỗ | Tên thư mục ảnh phải trùng tên file ghi âm; thêm `start.txt` (giờ bắt đầu ghi âm) |
| Tóm tắt / trả lời chậm bất thường | Đóng YouTube/game để giải phóng GPU; `ollama ps` phải ghi `100% GPU` cho qwen |
| Sửa code xong mà web không đổi | Đóng cửa sổ đen, mở lại `start_assistant.bat` |
| Máy ngủ giữa chừng | Settings → Power: “Make my device sleep after” = Never khi cắm sạc |

---

## 9. Giới hạn cần biết

- Bản chép là tự động: sai ở thuật ngữ, số liệu, công thức. Glossary sửa được lỗi lặp lại, không sửa được hết.
- Tóm tắt có thể **suy diễn sai “thông báo của giảng viên”** (bài kiểm tra đang làm trong tiết ≠ bài kiểm tra buổi sau) — đối chiếu bằng mốc thời gian.
- Model 9B có thể **ghép nhầm khái niệm giữa các bài**; kiểm tra chéo không phải lúc nào cũng bắt được.
- Đọc chữ trên ảnh bảng (`--ocr`) là thử nghiệm: chữ viết tay + công thức dễ sai — xem ảnh gốc trước khi tin.
- Không tách người nói (thầy / sinh viên).

## 10. Lộ trình tiếp theo

1. Nâng bộ câu hỏi chấm điểm lên 15–25 câu; chạy `eval.py` trước/sau mỗi thay đổi.
2. Bổ sung glossary cho từng môn từ các lỗi gặp khi đọc bản chép.
3. Kiểm tra tay vài câu được tô "xác nhận" (bấm "Xem câu gốc") để chắc Qwen không tự bênh câu trả lời của mình.
4. OCR tiếng Nga cho PDF scan; thử model lớn hơn khi nâng RAM lên 32 GB.
