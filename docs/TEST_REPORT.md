# TEST_REPORT · bản 0.1.3

Nhật ký thô của lần chạy từ đúng tệp ZIP phát hành nằm cùng thư mục kết quả trên AI-HUB (TEST_RUN_LINUX.txt, TEST_REPORT_LINUX.json, DOCTOR_LINUX.json, kèm hash ZIP).
Danh sách 74 bài bắt buộc: tests/expected_tests.txt. selftest tính CHƯA ĐẠT nếu có bài lỗi, bị bỏ qua, lỗi teardown hoặc thiếu bài bắt buộc.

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
