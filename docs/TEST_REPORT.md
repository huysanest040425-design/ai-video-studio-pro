# TEST_REPORT · bản 0.1.9

Nhật ký thô của lần chạy từ đúng tệp ZIP phát hành nằm cùng thư mục kết quả trên AI-HUB (TEST_RUN_LINUX.txt, TEST_REPORT_LINUX.json, DOCTOR_LINUX.json, kèm hash ZIP).
Danh sách 118 bài bắt buộc: tests/expected_tests.txt. selftest tính CHƯA ĐẠT nếu có bài lỗi, bị bỏ qua, lỗi teardown hoặc thiếu bài bắt buộc.

**Windows 10/11: CHƯA CHẠY** (chưa có máy Windows kết nối; KIEM_TRA_MAY.ps1 chưa được chạy ở đâu).

Nhóm bài mới ở 0.1.2 (ngoài các bài của 0.1.1):
- P0 media tham chiếu: tệp HLS và ffconcat đội lốt .mp4 bị từ chối, không truy cập mạng/tệp ngoài (protocol whitelist file + danh sách container).
- P0 ID: thêm ID có xuống dòng, tab, kiểu số/None/list/dict/bool; màu có xuống dòng/kiểu số; schema=True, fps=30.0, khóa lạ trong format, ID trùng khác hoa thường, ký tự điều khiển trong caption, budget 0.0.
- P1 hàng đợi: 2 tiến trình thật cùng nhận 1 job → đúng 1; worker mất lease dừng trong < 10 s và không ghi đè; nhịp tim giữ lease khi bước kéo dài hơn lease; khôi phục quá 3 lần → failed; job lỗi được đưa lại hàng đợi khi gửi lại cùng nội dung; CSDL 0.1.0 có job dở → đánh dấu failed an toàn.
- P1 duyệt/QA: câu đã duyệt chỉ miễn đúng vị trí, cụm lặp khác vẫn bị bắt; hashtag + caption.txt được quét; tiêu đề ảnh bìa dài tự thu nhỏ, quá dài báo lỗi không cắt.
- P1 CLI: lô CSV có dòng lỗi (ảnh không tồn tại, số giây sai) vẫn chạy các dòng còn lại và báo lỗi từng dòng.

Nhóm bài mới ở 0.1.3:
- P0-01: tệp ffconcat/HLS đội lốt .mp4 bị chặn bằng chữ ký đầu tệp trước khi FFmpeg mở (đo bằng spy: ffprobe không được gọi); gọi thẳng ffprobe cũng bị danh sách demuxer chặn trước bước dò; kiểm tra media trên bản sao trong vùng nhập của kho.
- P1-01: A mất lease giữa bước dựng, B nhận lại, dựng và công bố; A chạy tiếp bị chặn (LostLease), gói và CSDL của B không đổi một byte. Lỗi CSDL ở nhịp tim → coi như mất quyền.
- P1-02: duyệt thương mại bắt buộc người duyệt xác nhận đã tự kiểm hình, giọng, logo/bao bì, chữ; bản duyệt mất hiệu lực khi gỡ câu đã duyệt, quyền hết hạn, tài sản nguồn bị sửa.
- P1-03: format/aspect/scenes/hashtags sai kiểu → ManifestError; hashtag đứng riêng (TangDeKhang, tang_de_khang, GiảmGiá50, BồiBổ, Freeship) đều bị bắt; quét cả bản bỏ dấu.

Nhóm bài mới ở 0.1.4 (16 bài trong số này báo lỗi khi chạy trên mã 0.1.3):
- P0-01: thư mục hash, vùng nhập .nhap, thư mục kho gốc hoặc tệp đích trong kho bị thay bằng symlink trỏ ra ngoài → nhập bị từ chối, không ghi/đọc gì ngoài kho, tệp mồi giữ nguyên; verify_asset từ chối khi một thành phần đường dẫn là liên kết; thư mục exports/.staging là liên kết → job dừng, không ghi ra ngoài; reparse point/junction của Windows được coi là liên kết (giả lập thuộc tính tệp). Tệp tạm trong vùng nhập tạo bằng tên độc quyền (O_EXCL).
- P1-01: lease hết ngay trước nhánh xử lý lỗi hoặc nhánh hủy → worker cũ ném LostLease, không đổi trạng thái job; recover_stale nhận lại được. A dừng đúng lúc chuẩn âm thanh (finalize) hoặc lúc QA, B nhận lại và công bố, A chạy tiếp → bị chặn, CSDL và gói của B không đổi. Mọi ghi của worker (tiến độ, hủy, lỗi, bước) đi qua cùng một điều kiện token + trạng thái + lease.
- P1-02: đổi chủ sở hữu hoặc chứng từ khi trạng thái quyền giữ nguyên → bản duyệt thương mại và kỹ thuật mất hiệu lực; xóa chứng từ trong CSDL → mất hiệu lực và không duyệt lại được; tệp câu duyệt hỏng → verify trả False, approve từ chối; bản duyệt lưu đủ bản chụp quyền + 4 mục tự kiểm. Kiểm tra và ghi bản duyệt nằm trong cùng một giao dịch ghi độc quyền; tệp câu duyệt chỉ đọc một lần cho cả hash và lần quét.
- P1-03: từ/hashtag viết liền không dấu, không phân biệt hoa thường (tangdekhang, TANGDEKHANG, giamgia50, boibo, camket100, 50k, sale50) bị bắt, cả trong caption.txt cuối; từ trung tính (depdang, quatet, salerno, wholesale…) không bị bắt nhầm.

Nhóm bài mới ở 0.1.5 (7 bài, cả 7 báo lỗi khi chạy trên mã 0.1.4):
- P0-01: thư mục logs là liên kết → job dừng có kiểm soát, không tạo tệp nào ngoài gốc dữ liệu; exports/.staging là liên kết và tệp nhật ký mặc định là liên kết tới tệp mồi → tệp mồi không đổi nội dung lẫn thời điểm sửa; data_home() từ chối khi assets là liên kết, không tạo original/derived bên ngoài; open_append từ chối ghi qua liên kết (O_NOFOLLOW trên POSIX, kiểm thuộc tính reparse trên Windows). Nhật ký chỉ được ghi sau khi thư mục logs đã được kiểm; tệp stderr tạm của FFmpeg tạo bằng tên độc quyền.
- P1-02: verify_approval chạy trong một giao dịch ghi độc quyền; đúng lúc đang quét cụm từ, kết nối khác đổi chủ sở hữu bị chặn tới khi verify xong, ngay sau đó verify trả False; rules_hash của lần kiểm thương mại phải trùng bản duyệt. Chứng từ là đường dẫn tuyệt đối tới tệp → sao vào kho chứng từ chỉ đọc và kiểm hash; sửa hoặc xóa bản trong kho → mất hiệu lực. Chứng từ là mã tham chiếu → bản duyệt ghi rõ "chỉ kiểm có ghi, người duyệt tự kiểm chứng từ thật".

Nhóm bài mới ở 0.1.6 (7 bài, cả 7 báo lỗi khi chạy trên mã 0.1.5):
- P0-01: tệp ảnh/âm thanh mẫu cài sẵn là liên kết tới tệp mồi → tệp mồi không đổi (ảnh mẫu tạo trong thư mục mới tên độc quyền, xóa sau khi nhập kho); tệp CSDL studio.sqlite3 hoặc -wal/-shm/-journal là liên kết → từ chối mở, tệp mồi không đổi; approval.json trong thư mục xuất là liên kết → liên kết bị thay bằng tệp thật qua tệp tạm + os.replace, tệp mồi không đổi nội dung lẫn thời điểm sửa.
- P1-02: chứng từ phân loại rõ: đường dẫn tuyệt đối phải là tệp có thật (thiếu → từ chối cả khi nhập lẫn khi đổi quyền), mã tham chiếu phải bắt đầu bằng ref: hoặc generated:, các dạng khác (tên tệp tương đối, chuỗi tự do, 'ref:' rỗng, tự gõ 'file:') bị từ chối; không có bản ghi tài sản nào được tạo khi chứng từ sai.

Nhóm bài mới ở 0.1.7 (5 bài, cả 5 báo lỗi khi chạy trên mã 0.1.6):
- P0-01 liên kết cứng: studio.sqlite3 hoặc -wal là hard link tới CSDL ngoài vùng dữ liệu → từ chối mở, tệp ngoài không đổi byte/mtime, không có bảng nào được tạo; tệp nhật ký là hard link → từ chối ghi; tệp đích trong kho tài sản là hard link tới tệp ngoài → không chmod, không ghi, tệp ngoài giữ nguyên quyền và nội dung (áp dụng cả kho chứng từ). Báo cáo doctor --out và selftest ghi bằng tệp tạm + os.replace.
- P1-02 chứng từ dạng cũ: dòng quyền từ CSDL cũ có chứng từ không phải 'file:' đã lưu cũng không phải 'ref:'/'generated:' (vd. đường dẫn PDF tuyệt đối thiếu tệp) → bản duyệt cũ hết hiệu lực, duyệt thương mại bị từ chối với lời nhắc nhập lại chứng từ, dữ liệu không bị tự đổi thành mã tham chiếu; nhập lại 'ref:' rồi duyệt lại thì hợp lệ.

Nhóm bài mới ở 0.1.8 (4 bài, cả 4 báo lỗi khi chạy trên mã 0.1.7):
- P1-02: dòng quyền trong CSDL cũ có chứng từ chỉ là 'ref:' hoặc 'generated:' (rỗng hoặc toàn khoảng trắng sau dấu hai chấm) → bản duyệt thương mại hết hiệu lực, duyệt lại bị từ chối với lời nhắc nhập lại chứng từ.

Thử trên Windows thật (máy ảo GitHub Actions, Windows Server 2025 10.0.26100, Windows PowerShell 5.1, Python 3.12.10, FFmpeg 9.1 cài qua Chocolatey) với bản 0.1.8: cài đặt khóa hash + pip check đạt, kiểm tra máy đạt, 116/117 bài đạt. Bài lỗi: hủy dựng trong 5 giây — FFmpeg cài qua Chocolatey là tệp "shim" chạy ffmpeg thật ở tiến trình con; kill tiến trình cha để lại tiến trình con giữ tệp nhật ký tạm, nên xóa tệp bị WinError 32.
Sửa ở 0.1.9:
- Dừng FFmpeg (hủy/quá thời gian) bằng taskkill /F /T trên Windows để dừng cả cây tiến trình; xóa tệp tạm có thử lại, không làm hỏng kết quả nếu Windows còn giữ khóa.
- Bài thử liên kết chạy được cả khi Windows không có quyền Admin: thư mục dùng junction, tệp dùng liên kết cứng (cả hai đều phải bị từ chối).
- Bài mới test_P0_real_directory_junction_refused: trên Windows tạo junction THẬT trong kho (trên Linux là symlink thư mục), phải bị từ chối, không ghi gì ra ngoài.
