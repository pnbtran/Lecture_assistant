# Lịch sử thay đổi — Trợ lý bài giảng

## Bảo trì II · PR #18 · chưa gắn thẻ phát hành

- Đối chiếu môn và tài liệu khi tìm nguồn bài giảng. Kiểm tra đường dẫn cũ trước khi dùng.
- Dùng chung quy tắc tài liệu và quy trình phiên âm cho web và Watcher. Tập trung quản lý vòng đời Whisper và giải phóng tài nguyên khi kết thúc phiên.
- Ghi JSON qua tệp tạm. Tuần tự hóa cập nhật cài đặt trong cùng tiến trình và báo lỗi khi lưu thất bại.
- Kiểm tra tên môi trường LaTeX và đối chiếu cặp mở, đóng khi dựng MathML.
- Thêm kiểm thử hồi quy và kiểm tra quan hệ phụ thuộc giữa các mô-đun. Xem [kết quả vận hành](docs/STABILIZATION.md).

## Bảo trì 30/12/2026 · bản thử trên nền v2.17.2-dev

- Tách giao diện, thuật ngữ, quy tắc nhiệm vụ, BM25 và trích dẫn. Giữ điểm vào và định dạng dữ liệu hiện có.
- Đối chiếu nội dung nguồn khi dùng cache. Giữ bản tóm tắt cũ tới khi hoàn tất, lưu mốc làm tiếp, báo lỗi khi một phần công việc thất bại.
- Cảnh báo dấu, đơn vị, số mũ và công thức. Kiểm tra số với chính câu được trích. Đánh dấu thêm khoảng im lặng xen âm thanh ở đầu và cuối bài.
- Bổ sung workflow Windows và các kiểm thử hồi quy, gồm 32 ca trong `test_stabilization.py`. Bộ kiểm thử hiện có 369 ca, trong đó 4 ca cần công cụ sao lưu riêng. Xem [kết quả và giới hạn](docs/STABILIZATION.md) trước khi dùng trên dữ liệu thật.

## v2.17.2-dev — 27/12/2026 — Bỏ câu máy bịa

- **Nút “Đoạn này không có lời”** trong tab Đọc bài giảng, mục Kiểm tra / sửa: bỏ một câu Whisper bịa mà bộ lọc không nhận ra. Trang hiện lại đúng chữ sẽ bị bỏ và chỉ bỏ sau khi bạn xác nhận.
- Dòng đã bỏ vẫn hiện, gạch ngang, hoàn tác được hoặc gõ lời thật để thay. Bản máy và lịch sử sửa giữ nguyên (`app/review.py`, `app/transcript.py`).
- Hỏi đáp thôi dùng câu đó sau khi chọn **Cập nhật chỉ mục**. Tóm tắt máy, thẻ và nhiệm vụ đã tạo từ câu đó không tự làm lại.
- Chữ đã đổi từ lúc mở trang (phiên âm lại, sửa ở tab khác) thì máy chủ từ chối. Lưu ô trống vẫn bị từ chối như v2.17.1.
- **Nút “Tạo tiếp phần còn thiếu” không còn làm mất thẻ (28/12/2026).** Trước đây, sau khi câu lệnh tạo thẻ, glossary hoặc bản phiên âm đổi, nút viết lại cả bộ thẻ và mọi lượt duyệt mất hiệu lực. Câu mới trùng ý cũng đẩy thẻ cũ ra ngoài. Nay nút chỉ viết cho phần chưa có thẻ, giữ nguyên thẻ cũ cùng thứ tự, và báo khi không có gì để viết thêm (`app/study.py`, `app/exam.py`). Chưa có nút viết lại cả bộ.
- Thêm loại bản sửa `removed` trong `<bài>.review.json`, không cần chuyển đổi dữ liệu. Nếu quay lui: v2.17.1 hiện lại câu đã bỏ, v2.17.0 giấu hẳn đoạn đó.

## v2.17.1-dev — 27/12/2026 — Dấu của số liệu, bản sửa trống, ca đo không hợp lệ

- **Sai dấu không còn được tính là đúng khi chấm phiên âm:** trước đây `-3,7` và `+3,7`, `10⁻³` và `10³` bị coi là giống nhau. Nay phân biệt được, nhận cả dấu trừ Unicode và «минус 3,7». Gạch nối, khoảng `10–15` và gạch câu không bị hiểu thành dấu âm (`app/quantities.py`, `app/asr_eval.py`).
- **Chấm số liệu riêng** theo giá trị, dấu và đơn vị, không theo cách viết. Cột “s.dấu” đếm số đúng trị tuyệt đối mà sai dấu.
- **Chuẩn hoá chữ đổi từ v1 sang v2**, ghi ở trường `normalization` của tệp kết quả. Không so WER, CER giữa hai phiên bản.
- **Bản sửa trống không còn làm mất lời giảng:** máy chủ từ chối thay đoạn có lời bằng ô trống, khoảng trắng, ký tự tàng hình hoặc chỉ dấu câu, và nêu lý do ngay trong ô sửa. Bản sửa trống lưu từ v2.17 bị bỏ qua khi đọc, không bị xoá. Xác nhận “không có lời” và hoàn tác vẫn như cũ (`app/review.py`, `app/transcript.py`).
- **Ca đo không hợp lệ bị bỏ qua, kèm lý do,** thay vì bị tính nhầm là im lặng hoặc làm dừng cả lượt đo. Tệp ca không bị sửa.
- **Trung vị lệch mốc giờ** đúng cả khi số mẫu chẵn.
- **Mất điện giữa một chữ Nga:** chỗ cắt rơi vào giữa ký tự 2 byte từng làm bài không mở, không chạy tiếp được và chặn cập nhật chỉ mục của mọi bài. Nay chỉ bỏ đúng dòng dở (`app/lecture_tool.py`).
- Không đổi cấu hình Whisper, model, context, dependency, chính sách bảo mật, định dạng dữ liệu hay bản phiên âm gốc.
- Kiểm thử cũ `test_silence` từng lấy ca loại `clear` để trống làm ca im lặng, đúng lỗi vừa sửa. Đã đổi đầu vào sang loại `silence`, phần kiểm giữ nguyên.

Chưa có bản chép tay đã kiểm tra, nên **chưa có số đo nào cho thấy phiên âm chính xác hơn**. Whisper thật chưa chạy lại trong đợt này. Xem [cách đo và kết quả kiểm thử](docs/TRANSCRIPTION_BENCHMARK.md), [phát hiện còn lại và đề xuất](docs/TRANSCRIPTION_IMPROVEMENT_PLAN.md).

## v2.17.0-dev — 25/12/2026 — Kiểm tra và sửa bản phiên âm

- **Sửa lỗi mất lời giảng:** nếu máy tắt giữa lúc ghi rồi chạy tiếp, mọi đoạn sau dòng dở từng bị mất mà bài vẫn được đánh dấu xong.
- **Chỗ cần kiểm tra:** tab Đọc bài giảng đánh dấu đoạn thưa chữ, đoạn lặp, đoạn trải dài, khoảng trống, đầu và cuối bản ghi, và các đoạn trước đây bị ẩn không báo (`app/integrity.py`). Cờ là gợi ý nghe lại, không phải kết luận.
- **Nghe, sửa, phiên âm lại một đoạn:** nghe đúng đoạn, gõ lại, hoặc thử 8 cấu hình Whisper rồi chọn. Bản máy giữ nguyên, hoàn tác được (`app/review.py`, `app/retranscribe.py`).
- **Lưu độ tin cậy** của Whisper và cấu hình đã dùng cho các bài phiên âm từ nay.
- **Đo chất lượng bằng bản chép tay:** `do_phien_am.bat`, `app/asr_eval.py`.
- **Tuỳ chọn `--fine-timestamps`** cho mốc giờ chi tiết hơn, mặc định tắt.
- Cấu hình phiên âm mặc định không đổi. Chữ của các bài hiện có không đổi.
- **Câu rác không còn kéo theo lời thật:** trước đây một câu như “Субтитры сделал…” làm mất cả đoạn 30 giây đứng cạnh.
- Sửa phép đo RAM luôn trả về trống trên Windows (`app/runinfo.py`).

Chưa đo: WER, CER, tỷ lệ cảnh báo đúng. Bộ kiểm thử đạt trên Windows (271 ca, trước khi sửa phép đo RAM). Whisper thật đã chạy trên GPU; chưa cấu hình nào đủ tốt để đổi mặc định. Xem [audit](docs/TRANSCRIPTION_AUDIT.md), [benchmark](docs/TRANSCRIPTION_BENCHMARK.md), [kế hoạch](docs/TRANSCRIPTION_IMPROVEMENT_PLAN.md).

## v2.16.0-dev — 22/12/2026 — Giao diện mới, đọc lại bài giảng và ôn tập

- **Giao diện mới:** khung đọc trích đoạn gốc cạnh câu trả lời, trình phát cố định, nền tối, dùng được trên điện thoại.
- **Đọc bài giảng:** toàn bộ lời giảng theo mốc giờ, bản dịch Nga–Việt bằng Ollama trên máy, tóm tắt máy có mốc giờ để đối chiếu (`app/transcript.py`).
- **Ôn tập:** sơ đồ tư duy, thẻ từ vựng, thẻ khái niệm và quiz. Quiz khái niệm chỉ dùng thẻ đã duyệt (`app/study.py`).
- **Công thức** hiện dạng toán chuẩn trong thẻ, quiz, sơ đồ và tóm tắt. Trình duyệt tự vẽ bằng MathML, không cần thư viện hay mạng. Sửa lỗi công thức trong kết quả của model bị vỡ (`\beta` thành `eta`).
- **Gỡ tóm tắt bằng Claude khỏi web.** Web không còn chức năng gửi nội dung ra ngoài. Dòng lệnh `lecture_tool.py --llm claude` giữ nguyên.
- **Sửa lỗi:** kiểm tra chéo thất bại mà không báo; hai bản ứng dụng cùng chiếm một cổng trên Windows gây báo “phiên hết hạn”.
- Dữ liệu mới nằm trong `data/study/` và `*.translation_vi.json`. Không sửa bản ghi gốc, không đổi chỉ mục.
- **Ngày bài giảng thống nhất:** hỏi đáp, bộ lọc, thư viện, ôn tập và nhiệm vụ dùng chung một bảng ngày. Khi tên tệp và bản ghi âm nêu hai ngày khác nhau, ngày là “chưa xác định”. Bật bộ lọc ngày thì các bài này không được xét, kèm số lượng và lý do. Không lọc thì vẫn hiện đủ. Xác nhận ngày đúng ở tab Nhiệm vụ học tập, mục **Ngày bài giảng** (`app/lecture_dates.py`).
- **Cảnh báo số liệu trên thẻ khái niệm:** so số trong đáp án với lời giảng, đọc được số viết bằng chữ tiếng Nga, dấu phẩy thập phân, đơn vị và công thức. Tách “có thể mâu thuẫn” với “chưa xác minh”, kèm đoạn lời giảng và mốc giờ. Người học xác nhận hoặc sửa. Không tự sửa, ẩn hay xóa thẻ (`app/quantities.py`, `app/verification.py`, `app/study.py`). Bộ ôn thi xuất ra cũng có cảnh báo này.
- **`data/exclude.txt`:** bỏ một bài khỏi tìm kiếm và chỉ mục mà không xóa tệp.
- **`--force` không còn xóa bản phiên âm cũ:** bản cũ được đổi tên thành `<bài>.segments.bak-<giờ>.jsonl`.
- **Chuẩn hóa Unicode NFC** khi tách từ và đối chiếu câu trích. Bộ đệm từ khóa tự dựng lại một lần, không cần dựng lại chỉ mục.
- **Tiến độ dạng số** (“Bài 2/5”, “Phiên âm 43%”) hiện trên web. Nhật ký không còn tên bài, đường dẫn và lỗi thô (`app/progress.py`).

Chưa đo trên bài giảng thật: chất lượng bản dịch, chất lượng thẻ khái niệm, tỷ lệ cảnh báo số liệu đúng và thời gian chạy.

## v2.15.3-rc.2 — 22/12/2026

- Thông báo dựng xong chỉ mục không còn in đường dẫn, kèm kiểm thử hồi quy (PR #5).
- Thêm mẫu PR, quy tắc bỏ qua tệp tạm và lệnh `security_check.py --outgoing` để quét commit trước khi đẩy (PR #6).
- Rút gọn `AGENTS.md`, chuyển 21 quy tắc và Definition of Done sang `docs/security/RULES_1_21.md` (PR #7).

Không đổi thuật toán, định dạng dữ liệu hay runtime. Chưa xử lý: tách từ dạng Unicode NFD và các dòng in đường dẫn trong `lecture_tool.py`, `exam.py`.

## v2.15.3-rc.1 — 22/12/2026

Ứng viên phát hành từ PR #4. Gồm đánh giá câu trả lời, bộ lọc tìm kiếm, nhiệm vụ học tập và các bản sửa SQLite trên Windows. Đã rút gọn hướng dẫn sử dụng và cập nhật phiên bản trên tab trình duyệt. Không đổi định dạng dữ liệu.

Trước khi nâng cấp, sao lưu dữ liệu và chỉ mục. Nếu chỉ có chỉ mục cũ, dựng lại trong «index/lecture-v2». Chưa coi kiểm thử với dữ liệu tổng hợp là số đo chất lượng trên bài giảng thật.

## v2.15.3-dev — 22/12/2026 — Tương thích Windows: đóng kết nối SQLite tường minh; dữ liệu sai không gây HTTP 500
- **Nguyên nhân lỗi Windows** (`PermissionError [WinError 32]` trên `data/assignments/backups/assignments-*.db`,
  3 lỗi trong 199 ca trên Windows): `with sqlite3.connect(...) as con` chỉ quản lý giao dịch, KHÔNG đóng kết nối.
  `assignments.backup()` để hở 3 kết nối (nguồn, đích, kiểm `integrity_check`), kiểm thử để hở thêm 1; Windows khoá
  tệp đang mở nên không đổi tên/xoá/dọn thư mục tạm được. Trên Linux biểu hiện là `ResourceWarning: unclosed database`
  (37 cảnh báo khi chạy cả bộ với Python 3.13 → nay 0).
- **`app/assignments.py`**: `backup()` đóng tường minh cả hai kết nối bằng `contextlib.closing`, kể cả khi sao lưu
  hoặc `integrity_check` lỗi; `integrity_check` chạy trên chính kết nối đích (bỏ kết nối thứ ba). `connect()` đóng
  kết nối nếu khởi tạo lỗi (CSDL hỏng, phiên bản lược đồ mới hơn). Không đổi lược đồ, cơ chế xác nhận, luật hạn,
  chính sách giữ 10 bản sao lưu.
- **Dữ liệu sai → 400, không còn 500 / rơi kết nối** (tìm bằng thử dữ liệu lạ trên mọi API): `/api/ask` với `doc`
  không phải chuỗi (500) hoặc `k` = Infinity (`OverflowError`, máy chủ đóng kết nối không trả lời);
  `/api/assignments/update` với `deadline_date`/`obligation`/`category` là list/dict (500); `/api/assignments/add`
  với `deadline_date` không phải chuỗi (500); `lecture_id` lạ (NUL, quá dài) đã lưu làm `GET /api/assignments` rơi kết
  nối vì `audio_for()` dùng tên bài làm mẫu glob — nay so khớp tên chính xác (`os.path.normcase`, giữ không phân
  biệt hoa/thường trên Windows như trước).
- Tài liệu: ghi rõ giới hạn bộ nhớ của khóa API (`same_secret` tạo bytes tạm; `forget` chỉ bỏ tham chiếu; không có
  xoá trắng bộ nhớ an toàn) trong docstring và `docs/security/V2_15_REVIEW.md`.
- Kiểm thử: `tests/test_assignments.py` thêm `TestSqliteResources` (7 ca: tệp sao lưu mở lại/đổi tên/xoá được ngay,
  CSDL nguồn không đổi, đóng kết nối khi sao lưu lỗi / `integrity_check` lỗi / khởi tạo lỗi, giữ ≤10 bản, không còn kết
  nối mở sau mọi thao tác); `tests/test_app_api.py` thêm 2 ca (dữ liệu sai kiểu → 4xx; `audio_for` không coi tên bài là
  mẫu glob); `tests/test_codeql_remediation.py` thêm 1 ca (khóa không nằm trong tệp nào sau lượt gửi và sau phản hồi 502).

## v2.15.2-dev — 22/12/2026 — Bản vá bảo mật (tiếp): so khóa API trong luồng dòng lệnh, rà soát KeyBinding
- **`app/claude_optin.py`**: thêm `valid_key()` (khóa phải là ASCII in được, 1–512 ký tự, không khoảng trắng/CR/LF —
  chặn khóa rỗng, sai kiểu, có ký tự ngoài ASCII hoặc chèn header) và `same_secret()` (so thời gian hằng trên bytes,
  không ném lỗi với ký tự ngoài ASCII hay surrogate lẻ). Mọi chỗ kiểm tra/so khóa dùng hai hàm này; luồng dữ liệu
  công khai nay cũng từ chối gửi nếu khóa bị gỡ/đổi sau khi bạn duyệt (ghi `invalidated`, như luồng riêng tư).
  Cách xác nhận gửi (gõ `GUI <mã>`, 120 giây, một lần) không đổi.
- **`app/claude_web.py`** (rà soát `KeyBinding`): dùng chung `valid_key`/`same_secret`; ràng buộc khóa chỉ tạo sau mọi
  bước có thể lỗi của bản xem trước; mọi lượt đã tiêu vé đều bị xoá ràng buộc ở `finally` (thành công, sai mã, huỷ,
  che chữ không tìm thấy, lỗi gửi, ngoại lệ bất ngờ); khóa sai định dạng -> `configured: false`, `prepare` 400 trước
  khi phiên âm. Khóa gửi đi đúng là khóa đã so khớp; nhiều yêu cầu xác nhận đồng thời -> chỉ một lần gửi.
- Kiểm thử: `tests/test_codeql_remediation.py` thêm 13 ca (tổng 33): kiểm tĩnh không còn `==`/`!=` với khóa, khóa đổi/gỡ
  sau khi duyệt (web + 2 luồng dòng lệnh), khóa xấu bị từ chối trước khi làm việc, giải phóng ràng buộc ở mọi kết cục,
  4 yêu cầu xác nhận song song.
- Backlog: chuẩn hoá NFC trong `rag.py` ghi vào `docs/ROADMAP.md` (làm cùng lần dựng lại `index/lecture-v2`).

## v2.15.1-dev — 22/12/2026 — Sửa cảnh báo CodeQL (không tắt / không bỏ qua cảnh báo nào)
- **HIGH `app/claude_web.py`** (py/weak-sensitive-data-hashing): lượt duyệt gửi Claude lưu SHA-256 của
  `ANTHROPIC_API_KEY` để phát hiện khóa bị đổi giữa lúc xem trước và lúc gửi. Đây là *dấu vân tay để so khớp*, không
  phải xác thực hay lưu mật khẩu, nhưng không cần băm khóa: nay giữ **tham chiếu** tới khóa sẵn có trong tiến trình
  (`KeyBinding`: che khi in, không tuần tự hoá/sao chép được, so bằng `hmac.compare_digest`, xoá sau MỘT lần so,
  khi huỷ hoặc hết hạn). Phiên, vé, mã 6 số, digest và khóa lúc gửi đều so thời gian hằng, sai kiểu -> từ chối (403).
  Hành vi giữ nguyên: đổi/gỡ khóa -> 403, không gửi.
- **MEDIUM `app/retrieval.py`, `tests/_helpers.py`** (py/overly-large-range): dải `À-ỹ` (U+00C0–U+1EF9) trùm cả chữ Nga,
  Hy Lạp, Do Thái, Ả Rập… Nay các khối không chồng lấn: `0-9 A-Z a-z А-Я а-я Ё ё À-Ö Ø-ö ø-ɏ Ḁ-ỿ` (+ dấu kết hợp
  U+0300–U+036F), bỏ `×`/`÷`; chuẩn hoá NFC trước khi tách từ; giữ độ dài tối thiểu 3. Từ tách ra cho tiếng Nga/Việt/Anh
  giống hệt trước (kiểm trên bộ câu thử); văn bản dạng NFD nay cho cùng kết quả như NFC.
- Kiểm thử: `tests/test_codeql_remediation.py` (20 ca, gồm kiểm tĩnh “không hàm băm nào nhận khóa API” trên mọi module).

## v2.15.0-dev — 21/12/2026 — Academic Assignment Intelligence (nhánh `dev/v2.13-v2.15`, chưa merge)
- **`app/assignments.py`**: phát hiện yêu cầu của giảng viên từ bản phiên âm tiếng Nga bằng LUẬT (không gọi model,
  không mạng): bài tập về nhà, bài bắt buộc / không bắt buộc, sửa bài, hạn nộp, thi, консультация, защита,
  phần mềm, định dạng tài liệu, tiêu chí chấm, dặn dò quan trọng. Xử lý нужно / необходимо / обязательно / можно /
  не обязательно / не нужно / сдать / исправить / защитить…; loại câu hỏi (của sinh viên), việc làm trong lớp,
  ví dụ minh hoạ; tách mệnh đề khi một câu báo nhiều sự kiện.
- **Quy đổi hạn theo NGÀY BÀI GIẢNG** (`app/lecture_dates.py`): tên file → metadata ghi âm → `data\lecture_dates.json`;
  tên file ≠ metadata (vd `11.11 мех` ghi âm ngày 13.11) → *mâu thuẫn*, không quy đổi. Không dùng ngày hiện tại.
  “К следующему занятию” chỉ thành ngày khi có `data\schedule.json`. Đọc cả ngày nói bằng chữ («пятнадцатого января»).
- **SQLite** `data\assignments\assignments.db`: câu gốc, mốc thời gian, nguồn, mức bắt buộc, hạn gốc + hạn quy đổi +
  cách quy đổi, mức bằng chứng, trạng thái xác nhận, tiến độ, lịch sử thay đổi, liên kết (trùng / đổi hạn / huỷ /
  bổ sung). Không ghi đè mục bạn đã xác nhận / sửa / từ chối. Sao lưu + kiểm toàn vẹn trước mỗi lần ghi.
- **Tab “Nhiệm vụ học tập”** trên web: lọc môn / trạng thái / hạn / tiến độ; câu gốc tiếng Nga; nghe lại đúng phút;
  xác nhận / từ chối / sửa / đánh dấu hoàn thành / lịch sử; thêm nhiệm vụ bị sót; đánh dấu “đã duyệt xong bài”;
  xuất Markdown và `.ics` (tải về máy, không đồng bộ đi đâu).
- **Tích hợp**: “Xử lý bài giảng mới” và tự xử lý ghi âm mới quét nhiệm vụ sau khi phiên âm (tắt bằng
  `"assignments_auto": false` trong `data\settings.json`).
- **Đánh giá**: `assignments.py eval` tính Precision / Recall / F1 từ việc bạn duyệt (xác nhận = đúng, từ chối = sai,
  thêm bị sót = thiếu) trên các bài đã đánh dấu duyệt xong. Bộ 35 câu tổng hợp trong `tests\test_assignments.py`:
  P = R = F1 = 1,00 — **do cùng người viết luật và viết câu thử, không phản ánh hiệu năng trên ghi âm thật**.
- Đánh giá bảo mật: `docs\security\V2_15_REVIEW.md`.

## v2.14.0-dev — 21/12/2026 — Advanced RAG (nhánh `dev/v2.13-v2.15`, chưa merge; **mặc định vẫn là baseline**)
- **Thuật toán tìm tách ra `app/retrieval.py`**: cấu hình `RetrievalConfig` + preset (`baseline`, `rrf_k20`, `rrf_norm`,
  `no_phrase`, `dense_only`, `bm25_only`, `no_summary`, `no_expand`, `parent90`, `dedup`, `rerank`, `combined`).
  `baseline` tương đương từng đoạn với v2.12 (kiểm trên 60 bộ dữ liệu ngẫu nhiên). Chọn preset: `$env:RAG_RETRIEVAL_PRESET`.
  Lưu ý: RRF (k=60) đã có từ v2.4 — bản này cho phép tinh chỉnh và so sánh nó.
- **Hiểu câu hỏi** (`app/query_understanding.py`, luật, không LLM): ý định (lý thuyết, công thức, bài tập, yêu cầu,
  deadline, so sánh, thời gian, thuật ngữ), môn, ngày, số bài giảng, số bài tập, ký hiệu toán, thuật ngữ. Chỉ ghi lại;
  bộ lọc suy ra chỉ áp dụng khi preset bật `auto_filter` (mặc định tắt).
- **Lọc metadata**: web có *Từ ngày / đến / Loại nguồn*; API `/api/ask` nhận `date_from`, `date_to`, `only` (đã kiểm tra đầu vào).
- **Mở rộng ngữ cảnh**: cửa sổ ±90 s quanh đoạn tìm được (`parent90`), khử đoạn trùng nội dung (`dedup`, xử lý bài ghi
  trùng như `09.10 лк Динамика (1)`). **Reranker** ONNX cục bộ (`app/rerank.py`): tắt, không tự tải model.
- **Kiểm chứng 5 mức** (`app/verification.py`): SUPPORTED / PARTIALLY_SUPPORTED / INFERRED / CONTRADICTED / NOT_FOUND.
  Câu trích có thật chưa đủ: số liệu trong câu phải có trong nguồn; câu chỉ dựa trên **bản tóm tắt máy** là INFERRED.
  Mã chỉ hạ bậc. Faithfulness của eval tính theo trạng thái mới → **thấp hơn các lần chạy cũ là do định nghĩa chặt hơn**.
- **`eval.py ablate`** (`app/ablation.py`): mỗi câu dịch + nhúng một lần, mọi cấu hình xếp hạng trên cùng truy vấn;
  in Recall@1/3/5, MRR, P95 xếp hạng, ΔMRR + CI 95 %.
- **Sửa lỗi audit**: `doc_date` đọc tên `YYMMDD_…` (A1: 7 bài tháng 12 nay có ngày); câu trích tiếng Việt phải gần
  nguyên văn (H3).
- Đánh giá bảo mật: `docs/security/V2_14_REVIEW.md`. **Chưa có số đo trên máy thật** — chạy `eval.py ablate` để quyết định.

## v2.13.0-rc.1 — 21/12/2026 — Evaluation & Reliability (nhánh `dev/v2.13-v2.15`, chưa merge)
- **Chỉ số mới** (`app/metrics.py`): Recall@1/3/5/k, MRR, Citation precision/recall, Answer correctness, Faithfulness,
  Hallucination rate, Abstention accuracy (tách câu bẫy / từ chối nhầm), độ trễ P50/P95, RAM đỉnh (tiến trình Python),
  VRAM đỉnh (toàn GPU, `nvidia-smi`). Mỗi chỉ số ghi nhóm: **tự động / LLM chấm / người dùng**.
- **Bộ câu hỏi mở rộng** (`app/evalset.py`): khoá mới ID, CAT, SPLIT, STATUS, ORIGIN, REF, NOTE — file cũ đọc nguyên vẹn.
  `eval.py migrate` tạo `questions_v2.txt` (không sửa `questions.txt`). Câu chưa duyệt (`pending_review`) không được chấm.
  `--split dev|test`, `--category`, `--include-pending`.
- **Câu ứng viên**: `eval.py candidates --from feedback hoặc --from lectures --subject TEN_MON` → file mới `candidates-*.txt`, luôn `pending_review`;
  câu do model cục bộ đề xuất phải có câu gốc thật trong bản phiên âm.
- **Phản hồi trên web**: dưới câu trả lời đã chọn lưu — Chính xác / Sai nội dung / Sai nguồn / Dịch sai / Sai công thức /
  Thiếu thông tin / Nhập đáp án đúng / “dùng làm câu kiểm thử”. Lưu `data\feedback\feedback.jsonl` (chỉ ghi thêm).
  Lịch sử hỏi có thêm `id`, `subject` (dòng cũ không đổi).
- **Cấu hình mỗi lần chạy** (`app/runinfo.py`) lưu trong file kết quả: model, hash prompt, cấu hình truy xuất, phiên bản
  glossary, bộ câu hỏi, chỉ mục, Git nếu có. Không truy vấn danh sách model đang nạp.
- `eval.py compare A B` (vd `compare prev last`): chênh lệch các chỉ số truy xuất, MUST, faithfulness, độ trễ + khoảng tin cậy bootstrap 95 % + số câu đổi hạng.
  `compare` không tham số vẫn in bảng cũ.
- Kiểm thử: `tests/` (unittest có sẵn trong Python, không cần cài thêm) — chạy `& $env:RA_PYTHON -m unittest discover -s tests`.
- Thuật toán tìm kiếm / trả lời **không đổi** trong bản này.

## v2.12 — 09/12/2026 — 4 tính năng mới
- **Ôn thi theo môn** (`exam.py <môn>`, `on_thi.bat`, nút *Tạo bộ ôn thi* trên web cho môn đang chọn): mỗi ~10 phút lời
  giảng → câu hỏi kiểu вопрос билета + đáp án ngắn + câu gốc nguyên văn (code kiểm tra có thật, gắn đúng phút).
  Câu hỏi thi thật trong `data\exam\<môn>.txt` được trả lời bằng hỏi đáp có trích dẫn. Ra `data\exam\<môn>_on_thi.html`
  (thẻ lật, mở được trên điện thoại), `.tsv` (Anki), `.md`. Lưu kết quả từng đoạn: thêm bài mới chỉ sinh câu cho bài mới.
- **Tự xử lý ghi âm mới**: thả file vào `data\lectures\<môn>\`, chép xong ~2 phút app tự phiên âm + tóm tắt + cập nhật
  chỉ mục (ô *tự xử lý ghi âm mới* trên web, bật sẵn; lưu ở `data\settings.json`). Không mở web: `tu_dong_phien_am.bat`.
  Hai cách dùng chung khoá `data\lecture_out\.auto.lock` nên không chạy chồng.
- **Tìm chung hai trợ lý**: ô *+ tài liệu luận văn* → thêm tối đa 3 trang bài báo/luận văn cũ (chỉ mục của trợ lý luận văn,
  chỉ đọc) đủ gần nghĩa vào nguồn; “Mở trang” mở đúng PDF (đường `/media/thesis/`, chỉ trong `thesis_assistant\data`).
- **Gợi ý thuật ngữ**: sau mỗi bài (và `goi_y_thuat_ngu.bat`) → `data\glossary\<môn>.goi_y.txt`: từ Whisper nghe lạ (không
  có trong từ điển, gặp ≥ 2 lần) + từ đúng gần giống nhất (glossary, thuật ngữ của trợ lý luận văn, từ quen của môn).
  Đổi `?` → `+` rồi `goi_y_thuat_ngu.bat accept <môn>`; `-` = bỏ qua luôn.
- Kiểm tra câu gốc chặt hơn: câu trích bị đổi 1 từ trái nghĩa (tăng/giảm, острый/тупой, шарнир/защемл…) không còn được nhận.

## v2.11 — 09/12/2026 — rà soát bảo mật chung
- `start_assistant.bat` bật Ollama với `OLLAMA_HOST=127.0.0.1:11434` (không lỡ mở ra mạng).
- `security_check.py` kiểm tra cả cổng 8766 của trợ lý luận văn (báo riêng khi đang bật chế độ điện thoại).

## v2.10 — 02/12/2026 — sửa lỗi sau rà soát
- **Chỉ mục làm lại từ PowerShell khi web đang mở** không còn làm hỏng mọi câu hỏi (lỗi
  “operands could not be broadcast”): bộ nhớ tạm BM25 nhận ra danh sách đoạn đã đổi và tự làm mới.
- **Ghi chỉ mục an toàn khi bị ngắt** (máy ngủ, mất điện): ghi ra file tạm, đánh dấu `index.commit` khi đã đủ,
  rồi mới thay. Bị ngắt giữa chừng thì lần mở sau tự làm nốt hoặc giữ nguyên chỉ mục cũ — không phải nhúng lại từ đầu.
- Đổi model nhúng (`RA_EMBED_MODEL`) → tự làm lại toàn bộ chỉ mục, không trộn vector của hai model.
- `setup.ps1` dùng đúng một Ollama ở `D:\research_assistant\Ollama`, báo nếu thấy bản khác; không cài thêm bản thứ hai.
  `start_assistant.bat`, `phien_am.bat` mặc định trỏ tới bản này.
- Web: bấm “Cập nhật chỉ mục” nhiều lần liền chỉ chạy 1 việc; tham số `k` bị giới hạn 1–20, `only` phải là danh sách;
  yêu cầu Range sai trả 416; trang Lịch sử chỉ đọc phần cuối `history.jsonl` (nhanh khi file lớn).

## v2.9 — 02/12/2026 — tìm đúng cụm thuật ngữ
- Tìm kiếm thêm một danh sách xếp hạng theo **cụm từ liền nhau** (sau khi đưa về dạng gốc): đoạn có đúng
  «матрица масс» được ưu tiên hơn đoạn «матрица жёсткости». Cụm càng hiếm trong chỉ mục càng nặng ký. Trọng số ×2.
  Lỗi gặp thật: hỏi “cách xây dựng ma trận khối lượng” (tất cả các môn) → trả nguồn 11.11 мех (ma trận độ cứng),
  trong khi bài 11.11 динамика có nói «матрица масс».
- Web nhớ ô **Môn** đã chọn lần trước; cảnh báo khi câu trả lời lấy nguồn từ nhiều môn mà chưa chọn môn.

## v2.8 — 02/12/2026 — câu trả lời gọn + công cụ an toàn
- Phân tích đề: bỏ câu “Bài giảng đã xử lý chưa nói rõ…” khi bước đó đã được giải thích có nguồn; chỉ thêm câu này
  khi sau kiểm tra chéo không còn câu nào có nguồn.
- Không còn chữ tiếng Anh “Lecturer/teacher” trong câu trả lời tiếng Việt (prompt + sửa tự động thành “thầy”).
- `security_check.bat` / `app\security_check.py`: tự kiểm tra quyền admin, cổng mở ra mạng, biến môi trường Ollama,
  quyền ghi thư mục, phiên bản Ollama/Git/Python so với bản mới nhất, lỗ hổng đã công bố của từng thư viện (PyPI/OSV).
- `requirements-lock.txt` (tạo trên máy bằng `pip freeze`): cố định đúng bộ thư viện đang chạy ổn;
  `setup.ps1` ưu tiên file này. Tên có dạng `requirements*.txt` để Dependabot theo dõi được.
- README: thêm mục 7 “An toàn”.
- Content-Type cố định (v2.7) còn chặn một rủi ro phụ: file .html/.svg lỡ nằm trong data\\ không còn được phục vụ như trang web chạy được trong app.

## v2.7 — 02/12/2026 — sửa các cảnh báo CodeQL
- Đường dẫn file trong URL được kiểm tra bằng chữ trước khi chạm ổ đĩa: chặn `..`, đường dẫn tuyệt đối và
  đường dẫn mạng `\\máy\thư-mục` (Windows có thể tự gửi mã băm mật khẩu tới máy đó). CodeQL #2–#5.
- Content-Type lấy từ danh sách cố định theo đuôi file. CodeQL #1.
- Regex tách từ giới hạn độ dài số mục (phòng xa: đo thực tế bản cũ cũng không chậm, nhưng CodeQL cảnh báo); câu hỏi tối đa 3000 ký tự. CodeQL #6.
- Chặn trang lạ nhúng `<img>`/`<audio>` trỏ vào app (kiểm tra `Sec-Fetch-Site`).
- `phien_am.bat`: tên file có `&`, `|`, `<`, `>` không còn bị chạy thành lệnh khi kéo thả.

## v2.6 — 02/12/2026 — bảo mật
- Web app chỉ nhận yêu cầu có `Host` là `127.0.0.1`/`localhost` đúng cổng (chặn DNS rebinding: trang lạ đọc lịch sử, bản chép, audio).
- POST chỉ nhận `Content-Type: application/json` và `Origin` của chính app (chặn trang lạ tự bấm “Cập nhật chỉ mục”, “Xử lý bài giảng”…).
- Thêm header bảo mật (CSP, chống nhúng khung, nosniff); giới hạn kích thước POST; Range sai trả 416.
- `.gitignore` chặn thêm `.env`, ảnh, zip, docx, file chỉ mục.
- Bỏ chi tiết cấu hình máy cá nhân khỏi CHANGELOG và chú thích code.

## v2.5 — 02/12/2026
- Phân tích đề: mặc định **bỏ câu nguồn không xác nhận** (ghi “[đã bỏ N câu…]”); `rag.py task … --all` để giữ lại.
- Câu “Yêu cầu:” ngắn (≤ 25 từ), không chép công thức; thuật ngữ Nga viết bằng chữ Kirin, không phiên âm Latin.
- `--strict` giữ dấu (?) cho câu chỉ đúng một phần.

## v2.4 — 02/12/2026

### Mới
- **Chấm điểm** `app\eval.py` (`init`, `run`, `run --fast`, `compare`): bộ câu hỏi có đáp án, so với lần chạy trước.
- **Glossary sửa thuật ngữ** `data\glossary\<môn>.txt` (+ `_chung.txt`): sửa cố định (`sai => đúng`, `*` giữ đuôi)
  và sửa từ lạ gần giống thuật ngữ đúng; ghi chỗ sửa vào `<bài>.corrections.tsv`, bản ghi gốc giữ nguyên.
- **Ảnh chụp bảng** `app\boards.py`: `data\boards\<môn>\<bài>\*.jpg` → gắn mốc thời gian (EXIF / tên file Samsung,
  `start.txt` khi cần), hiện dưới đoạn bài giảng cùng lúc; `--ocr` đọc chữ (thử nghiệm).
- **Phân tích đề / bài giải** (`rag.py task <file>`, nút “Phân tích đề” trên web): tách theo mục 3.1, 3.2… →
  mỗi bước: yêu cầu + thầy giảng ở buổi nào, phút nào, dạy thế nào. Lưu `index\tasks\<file>.md`.

### Kiểm tra chéo
- Bắt buộc **dẫn câu gốc** từ nguồn; code đối chiếu câu đó có thật trong nguồn (không có → “không dẫn được câu gốc”).
- Model kiểm tra chéo: **qwen3.5:9b** (trước: gemma3:4b). Gemma giữ cho “ý kiến thứ hai”.
- Câu kết luận cuối và câu “Yêu cầu:” (nhắc lại đề) không còn bị tô đỏ.
- Web hiện câu trả lời trước, tô màu sau.

### Tốc độ
- Câu hỏi nhúng bằng bge-m3 trên CPU, `OLLAMA_MAX_LOADED_MODELS=2`: Qwen nằm yên trên GPU.
- Câu hỏi tiếng Nga bỏ bước dịch; chỉ mục giữ trong bộ nhớ (web không đọc lại đĩa mỗi 3 giây).
- In thời gian từng bước (dịch · tìm · trả lời · kiểm tra chéo).

### Sửa lỗi
- Python không gọi được Ollama khi Windows đặt proxy hệ thống → luôn gọi thẳng `127.0.0.1`.
- Model lặp từ vô tận (“tích phân tích phân…”) → phát hiện và sinh lại.
- Công thức PDF lỗi font (∫ Σ √, chỉ số dưới) được sửa trước khi đưa cho model.
- Tìm kiếm giữ số mục kiểu “3.7”, “РГР 2”; tên PDF như `3.7.pdf` không còn bị hiểu là ngày 3/7.
- Đọc ngày từ tên `27.11 …`, `11. 11 …`, `1610 …`; báo bài ghi âm trùng nhau khi cập nhật chỉ mục.
- `--llm auto` không có khoá API thì dùng Ollama (trước: bỏ qua tóm tắt mà không báo rõ).
- File 0 đoạn (vd `.boards.json` chưa có ảnh đọc chữ) không bị xử lý lại mỗi lần cập nhật chỉ mục.
- `start_assistant.bat` / `phien_am.bat` tìm Ollama ở `..\Ollama\` khi không có `runtime\ollama\`.

### Điểm (eval, 11 câu)
| Mốc | Tìm ra đoạn đúng | Đủ ý bắt buộc | Câu được xác nhận (có câu gốc) | Giây/câu |
|---|---|---|---|---|
| v2, kiểm tra chéo gemma3:4b | 0,8–0,9 | 0,75 | 0,11–0,13 | 24–25 |
| v2.2+, kiểm tra chéo qwen3.5:9b | 0,9 | 0,75 | 0,60 | 15 |

### Môi trường (02/12/2026)
- `runtime\python_env` tạo lại bằng Python 3.12.13 (bản Python 3.11 gốc không còn).
- Biến người dùng: `RA_OLLAMA=D:\research_assistant\Ollama\ollama.exe`, `OLLAMA_MAX_LOADED_MODELS=2`.
- Thêm thư viện: `pillow`.

## v1 — 11/2026
- Phiên âm Whisper large-v3 (theo lô, lọc nhấn cao tần), tóm tắt qwen3.5:9b, hỏi đáp bge-m3 + BM25,
  kiểm tra chéo gemma3:4b, giao diện web, chia theo môn.
