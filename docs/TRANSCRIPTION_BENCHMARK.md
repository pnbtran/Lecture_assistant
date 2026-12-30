# Đo chất lượng phiên âm (v2.17, cập nhật v2.17.1)

Xem [kết quả bảo trì ngày 30/12/2026](STABILIZATION.md) về lần thử đổi model trên GPU. Bảng dưới đây giữ số liệu của đợt đo trước. Chưa có WER/CER được xác nhận.

## Trạng thái

| Chỉ số | Trước | Sau | Ghi chú |
|---|---|---|---|
| WER, CER | chưa đo | chưa đo | chưa có bản chép tay đã kiểm tra |
| Đúng tên riêng, thuật ngữ, số | chưa đo | chưa đo | như trên |
| Tỷ lệ bỏ sót, chữ thừa, lệch mốc giờ | chưa đo | chưa đo | như trên |
| Đỉnh VRAM toàn GPU khi so các cấu hình | chưa đo | 7715 MB | GPU 8 GB; riêng `hien_tai` 6792 MB |
| Đỉnh RAM của tiến trình đo | chưa đo | 3148 MB | một bản ghi 38 phút; bài dài hơn sẽ tốn hơn |
| Chữ của 27 bài hiện có | 1970 đoạn | giống hệt | cùng mã băm, gồm cả đoạn đưa vào chỉ mục |
| Tham số gọi Whisper mặc định | — | không đổi | có kiểm thử khoá lại |
| Lời còn lại sau sự cố giữa lúc ghi (ca thử 4 đoạn) | 1 đoạn | 4 đoạn | dữ liệu giả |
| Chỗ đáng nghi hiện cho người đọc, bản ghi 38 phút | 0 | 9 chỗ không có chữ, cùng cờ trên từng đoạn | gồm 8 đoạn từng bị ẩn |

**Chưa thể nói độ chính xác nhận dạng đã tăng.** v2.17 sửa mất dữ liệu, làm lộ chỗ đáng nghi và cho phép sửa.

Hệ số thời gian thực: bản đo cũ ngày 19/11 ghi 14,6 giây và 8,6 giây cho hai đoạn 10 phút với cấu hình tương đương mặc định, tức 0,024 và 0,014. Chưa đo lại.

Phần đo âm lượng thêm vào mỗi lượt phiên âm mất 0,4–0,7 giây cho bài 80–120 phút (đo trên máy ảo 4 nhân, không tính giải mã).

## Chạy trên GPU (25/12/2026, hai lượt, 3 ca nháp của cùng một bản ghi)

Chưa có bản chép tay, nên đây chỉ là so các cấu hình với nhau, **không phải độ chính xác**.

| Cấu hình | Hệ số thời gian thực (lượt 2) | Từ/phút |
|---|---|---|
| `hien_tai` | 0,029 | 42,3 |
| `vad_nhay` | 0,028 | 41,0 |
| `beam_10` | 0,030 | 33,3 (bị trừ một đoạn do lỗi lọc, đã sửa sau lượt này) |
| `moc_min` | 0,034 | 42,9 |
| `khong_vad` | 0,040 | 42,9 |
| `ngu_canh` | 0,055 | 31,4 |

- **Lặp lại được:** hai ca giữ nguyên mốc cho chữ giống hệt ở cả 6 cấu hình trong hai lượt.
### Câu người nghe đã xác nhận (25/12/2026)

Người dùng nghe và xác nhận bốn câu có thật trong bản ghi. Ba câu trong số này được hỏi vì nghi bị mất, nên tỷ lệ dưới đây **không** đại diện cho cả bài.

| Bản | Họ ở 00:30:20 | Câu sau đó | Họ ở 00:30:31 | Câu ở 00:36:31 |
|---|---|---|---|---|
| Bản phiên âm cả bài | mất | có | mất | mất |
| `hien_tai`, `vad_nhay`, `khong_vad` trên đoạn ngắn | mất | có | có | có |
| `beam_10`, `moc_min` trên đoạn ngắn | mất | thiếu một từ | có | có |
| `ngu_canh` | mất | mất | mất | có |

- Cùng cấu hình mặc định, chạy trên đoạn ngắn thì lấy lại được 2 trong 3 chỗ mất. Model nghe được hai chỗ đó; cách chia âm thanh khi chạy cả bài nhiều khả năng là nguyên nhân, chưa chứng minh.
- Họ ba chữ ở 00:30:20 thì chưa cấu hình nào nhận ra.

### Chạy trọn bản ghi 38 phút (25/12/2026, lượt 3)

| Cấu hình | Họ ở 30:20 | Câu sau đó | Họ ở 30:31 | Câu ở 36:31 | Số từ | Đoạn bị ẩn | Giây xử lý |
|---|---|---|---|---|---|---|---|
| `hien_tai` | mất | có | mất | mất | 1643 | 8 (277 s) | 39,0 |
| `vad_nhay` | mất | **mất** | mất | có, sai chữ | 1785 | 6 (162 s) | 43,3 |
| `beam_10` | mất | có | mất | mất | 1676 | 6 (190 s) | 50,1 |
| `moc_min` | mất | có | mất | mất | 1901 | 11 (522 s) | 53,1 |
| `khoi_15` (lượt 4) | mất | mất | mất | mất | 1600 | 24 (330 s) | 61,5 |
| `cua_so` (lượt 5) | mất | có | **có** | **có** | 1624 | 10 (280 s) | 43,1 |
| `cua_so_lech` (lượt 5) | mất | mất | mất | có | 1699 | 10 (280 s) | 44,1 |

- **Lỗi lặp lại chính xác:** `hien_tai` cho chữ giống hệt bản đang lưu (0 từ khác trên 1643). Chỗ mất không phải ngẫu nhiên; chạy lại cả bài bằng cấu hình cũ là vô ích.
- **Không cấu hình nào tốt hơn rõ.** `vad_nhay` lấy lại một câu nhưng làm mất câu khác. Số từ nhiều hơn không chứng minh đúng hơn.
- **Cách chia âm thanh có ảnh hưởng:** cùng tham số, chạy đoạn ngắn thì lấy lại được hai chỗ mà chạy cả bài thì mất.
- **Quyết định:** giữ nguyên cấu hình mặc định.
- **Khối 15 giây tệ hơn:** giả thuyết "khối ngắn hơn thì đỡ rơi câu" bị bác bỏ. Đã bỏ cấu hình này.
- **Nguyên nhân của câu ở 36:31:** đầu câu nằm trong khoảng 2190,0–2192,2 giây mà VAD cắt bỏ ở bốn cấu hình dùng ngưỡng 0,25. Hạ ngưỡng còn 0,1 thì câu xuất hiện.
- **Họ ở 30:31:** ở `khoi_15`, VAD cắt từ 1822,7 đến 1832,7 giây, trùm lên đầu tên này. Ở `hien_tai` nhiều khả năng cũng vậy, nhưng mốc giờ quá thô để chứng minh.
- **Bỏ VAD, cắt đều 28 giây:** `cua_so` giữ 3/4 câu, tốt nhất trong các cấu hình chạy trọn bài. Nhưng chỉ cần lệch điểm cắt 14 giây (`cua_so_lech`) là còn 1/4, nên chưa thể coi là hơn hẳn. Họ ở 30:31 nằm 12 giây sau điểm cắt ở `cua_so` (có), nhưng 26 giây sau điểm cắt ở `cua_so_lech` (mất).
- **Bản ghi này rất không ổn định:** hai bản cắt đều khác nhau 46% số từ. Đây là buổi trả bài có nhiều trò chuyện, không đại diện cho bài giảng.
- **Bước tiếp:** ngừng dò trên bản ghi này. Chạy trên bốn đoạn 110 giây của bốn bài khác, vị trí chọn theo quy tắc cố định, rồi hỏi người nghe về những chỗ các cấu hình không khớp nhau.
- **VRAM trọn bài, toàn GPU:** `hien_tai` 6792, `vad_nhay` 6821, `khoi_15` 6797, `beam_10` 7691, `moc_min` 7588 MB. Các số sau có thể gồm bộ nhớ thư viện giữ lại từ lượt trước. `beam_10` còn quá ít dự phòng trên GPU 8 GB.
- **Cảnh báo:** đang chọn hướng thử dựa trên bốn câu của một bản ghi. Phải kiểm lại trên bài khác trước khi kết luận.

### Quan sát khác

- **Mốc 00:30:20:** cả 5 cấu hình không thêm ngữ cảnh đều ra câu tham chiếu; `khong_vad` đặt câu ở 00:30:20,2.
- **Tên riêng khác:** cả 5 cấu hình đó ra thêm một họ khoảng 11 giây sau mốc trên. Bản phiên âm cả bài không có họ này.
- **Cuối bản ghi:** cả 6 cấu hình ra một câu khoảng 3 giây (khác nhau ở một động từ) không có trong bản phiên âm cả bài. Người nghe đã xác nhận có câu này.
- **Hơn một phút cuối:** mỗi cấu hình ra một nội dung khác nhau, nhiều cấu hình ra câu rác. Phần này không đáng tin.
- **Điểm cắt ảnh hưởng kết quả:** dời đầu ca cuối bài 5 giây thì cùng một cấu hình ra chữ khác ở phần không rõ.
- **`ngu_canh` bỏ mất câu** mà các cấu hình khác đều có, ở hai ca đầu. Chưa nên dùng làm mặc định.

## Cách đo trên máy

1. Đóng trợ lý web để đủ bộ nhớ GPU.
2. Chạy `do_phien_am.bat`. Lần đầu, tệp này đo âm lượng cho các bài cũ rồi chạy các cấu hình trên những ca đang có.
3. Mở từng ca trong `data/eval/asr/`, nghe đúng đoạn đó và chép **mọi** lời nghe được vào `text`. Liệt kê mọi số liệu vào `numbers`, kèm dấu và đơn vị đúng như lời nói: `"-25 кН"`, `"10–15 мм"`, `"3,7 × 10⁻³"`. Muốn chỉ chấm con số thì bỏ đơn vị.
4. Đổi `status` thành `verified` và điền `checked_by`. Chạy lại `do_phien_am.bat`.

Tạo ca mới, chạy trong thư mục `app` bằng Python của dự án:

```
python asr_eval.py new "<môn>/<tệp ghi âm>" --start 12:30 --end 13:15 --cat terms
```

Lời trong ca không được đưa vào prompt của Whisper; có kiểm thử cho việc này.

| Ca | Được chấm |
|---|---|
| `draft` | tốc độ, số từ, câu trong `heard`; không bao giờ có WER |
| `verified`, loại có lời, `text` có chữ | WER, CER, tên, thuật ngữ, số, lệch mốc giờ |
| `verified`, loại `silence`, `text` trống | chữ bịa mỗi phút |
| không hợp lệ | không chạy, không chấm; màn hình và trường `excluded` nêu lý do |

Ca không hợp lệ khi: tệp không đọc được; sai `cat`, `status`, mốc giờ hoặc kiểu dữ liệu; `verified` mà thiếu `checked_by`; loại có lời mà `text` trống; loại `silence` mà `text` có chữ; không tìm thấy ghi âm; `end` vượt quá độ dài bản ghi. Chương trình không sửa tệp ca. Đoạn chỉ có tiếng ồn, không có lời, thì chọn loại `silence`.

## Mười loại ca

| Mã | Tình huống | Hiện có |
|---|---|---|
| `clear` | Giảng viên nói rõ | 1 nháp |
| `far` | Nói xa micro | 1 nháp |
| `overlap` | Nhiều người nói cùng lúc | chưa |
| `names` | Điểm danh, tên riêng | 1 nháp, thêm 1 ca cả bản ghi đang tắt (`names-02.json.off`) |
| `terms` | Thuật ngữ | 1 nháp |
| `numbers` | Công thức, số liệu | 1 nháp |
| `short` | Lời ngắn dưới 3 giây | 1 nháp (mốc 00:30:20) |
| `silence` | Im lặng dài | chưa |
| `noise` | Ồn mạnh | chưa |
| `tail` | Cuối bản ghi | 1 nháp |

Nên có ít nhất 3 đoạn, mỗi đoạn 30–60 giây, cho mỗi loại, lấy từ nhiều môn.

## Cấu hình được so

| Mã | Nội dung | Giới hạn |
|---|---|---|
| `hien_tai` | cấu hình mặc định | 60 phút |
| `vad_nhay` | VAD ngưỡng 0,1; im lặng 500 ms; đệm 800 ms | 60 phút |
| `beam_10` | beam 10 | 60 phút |
| `moc_min` | mốc giờ chi tiết | 60 phút |
| `cua_so`, `cua_so_lech` | cắt đều 28 giây, không VAD; bản sau lệch 14 giây | 60 phút |
| `khong_vad` | không VAD, có mốc theo từ | 120 giây |
| `ngu_canh` | như trên, thêm 10 giây âm thanh mỗi bên | 120 giây |

## Định nghĩa

- **WER, CER:** (thay + thiếu + thừa) / số từ hoặc ký tự trong bản chép tay. Không phân biệt hoa thường, bỏ dấu câu, ё = е, 3,7 = 3.7. Số giữ dấu âm, xem mục Phiên bản chuẩn hoá.
- **Bỏ sót:** số từ thiếu / số từ chép tay. **Chữ thừa:** số từ thừa / số từ chép tay.
- **Bịa khi im lặng:** số từ máy ghi mỗi phút, chỉ trên ca `silence` đã kiểm tra.
- **Tên, thuật ngữ:** tỷ lệ mục xuất hiện đúng nguyên dạng. Sai biến cách tính là sai.
- **Số:** tỷ lệ mục trong `numbers` có trong bản máy với đúng **giá trị, dấu** và đơn vị (nếu mục có ghi). Không so cách viết: `-25 кН` = «минус двадцать пять килоньютон», 25 мм = 2,5 см. Số không được liệt kê thì không được chấm ở cột này.
- **s.dấu:** số mục đúng trị tuyệt đối mà sai dấu. Các mục này đã bị tính là sai ở cột “số”.
- **Nghe:** tỷ lệ câu ngắn đã được người nghe xác nhận (`heard`) có trong bản máy, trong khoảng ±5 giây. Dùng khi chưa chép tay cả đoạn, không thay cho WER.
- **Lệch mốc giờ:** trung vị khoảng cách từ mốc chép tay tới đầu đoạn máy chứa câu đó. Số mẫu chẵn thì lấy trung bình hai giá trị giữa.
- Gộp nhiều ca bằng tổng chia tổng. So cấu hình chỉ trên các ca mọi cấu hình đều chạy được.

## Phiên bản chuẩn hoá

Tệp kết quả ghi ở trường `normalization`. Tệp không có trường này là v1. **Không so WER, CER, tên, thuật ngữ, số giữa hai phiên bản;** muốn so thì đo lại. Hiện chưa có kết quả WER nào theo v1.

| Bản | Dùng từ | Nội dung |
|---|---|---|
| v1 | v2.17.0 | bỏ mọi dấu âm: `-3,7` = `+3,7`, `10⁻³` = `10³` |
| v2 | v2.17.1 | giữ dấu âm của số và số mũ; «минус 3,7» = `-3,7`; `+3,7` = `3,7`; `м²` = `м2`; gạch nối U+2010, U+2011 = `-` |

- **Là dấu âm:** `-3,7`, `− 3,7`, `M = - 25`, `момент -25`, «минус 25», hàng ma trận `12 -6 -12`.
- **Không phải dấu âm:** khoảng `10–15`, `10 - 15`; ký hiệu `СП-20`; gạch câu `длина – 3 м`, `— 25 метров`; phép trừ «5 минус 3».
- **Giới hạn:** `±5` được đọc là `5`. Dạng `2.1e5` không được hiểu, hãy ghi `2,1 × 10⁵`. `x - 5` với gạch thường và khoảng trắng hai bên bị coi là gạch câu, hãy ghi `x − 5` hoặc «икс минус 5».
- **Kiểm trên 27 bản phiên âm thật (2005 đoạn):** v2 chỉ khác v1 ở 26 đoạn, đều do gộp «минус N» thành một số. Các từ khác giữ nguyên.

## Khi nào đổi mặc định

Đề xuất, chờ người dùng duyệt:

- ít nhất 30 ca đã kiểm tra, đủ mười loại;
- WER và tỷ lệ bỏ sót đều giảm, khoảng tin cậy 95% của chênh lệch theo ca không chứa 0;
- chữ thừa và bịa khi im lặng không tăng;
- thời gian tăng không quá 15%, RAM và VRAM tăng không quá 10% (theo `docs/security/RULES_1_21.md`).

## Kiểm thử đã chạy

| Kiểm thử | Môi trường | Kết quả |
|---|---|---|
| Bộ gốc trước khi sửa | Linux, Python 3.10 có lớp bù | 245 ca, đạt, 2 bỏ qua |
| Toàn bộ sau khi sửa | như trên | 277 ca, đạt, 2 bỏ qua |
| API và v2.17 | Linux, Python 3.13 | 40 ca, đạt |
| Giao diện bằng Chromium, dữ liệu giả | Linux | đạt: nghe, phiên âm lại, dùng bản mới, sửa, hoàn tác, lọc, màn hình điện thoại |
| Toàn bộ, người dùng chạy 25/12/2026 | Windows, Python của dự án | 271 ca, đạt, không bỏ qua ca nào (trước 6 ca thêm sau đó) |
| Whisper thật trên GPU, 25/12/2026 | Windows, cuda | chạy được 6 cấu hình trên 3 ca nháp |
| Bản gốc trước v2.17.1, 27/12/2026 | Windows 11, Python 3.12.16 của dự án | 277 ca, đạt, không bỏ qua ca nào |
| v2.17.1, 27/12/2026 | Windows 11, Python 3.12.16 của dự án | 307 ca, đạt, không bỏ qua ca nào |
| v2.17.1 | Linux, Python 3.10 có lớp bù | 307 ca, đạt, 2 bỏ qua |
| Giao diện v2.17.1 bằng Chromium, dữ liệu giả | Linux, Python 3.13 | 25 bước, đạt: từ chối ô trống, sửa, hoàn tác, xác nhận im lặng, chỉ mục, màn hình điện thoại |
| v2.17.2, 27/12/2026 | Windows 11, Python 3.12.16 của dự án | 315 ca, đạt, không bỏ qua ca nào |
| v2.17.2 | Linux, Python 3.10 có lớp bù | 315 ca, đạt, 2 bỏ qua |
| v2.17.2 kèm sửa nút tạo thẻ, 28/12/2026 | Linux, Python 3.10 có lớp bù | 321 ca, đạt, 2 bỏ qua |
| v2.17.2 kèm sửa nút tạo thẻ, 28/12/2026 | Windows 11, Python 3.12.16 của dự án | 321 ca, đạt, không bỏ qua ca nào |
| Nút tạo thẻ bằng Chromium, dữ liệu giả | Linux, Python 3.13 | 13 bước, đạt |
| Nút bỏ câu máy bịa bằng Chromium, dữ liệu giả | Linux, Python 3.13 | 23 bước, đạt; 25 bước của v2.17.1 vẫn đạt |
| v2.17.1 và v2.17.2 với Whisper thật trên GPU | — | **chưa chạy** |

Hai ca bỏ qua trên Linux chỉ chạy trên console Windows. Lớp bù thêm `TestCase.enterContext` và `Path.is_junction` cho Python 3.10, không nằm trong mã dự án.

Chạy lại trên Windows sau mỗi lần sửa mã, trong thư mục dự án:

```
..\runtime\python_env\Scripts\python.exe -B -m unittest discover -s tests
```
