# TEST_REPORT · bản 0.1.2

Nhật ký thô của lần chạy từ đúng tệp ZIP phát hành nằm cùng thư mục kết quả trên AI-HUB (TEST_RUN_LINUX.txt, TEST_REPORT_LINUX.json, DOCTOR_LINUX.json, kèm hash ZIP).
Danh sách 64 bài bắt buộc: tests/expected_tests.txt. selftest tính CHƯA ĐẠT nếu có bài lỗi, bị bỏ qua, lỗi teardown hoặc thiếu bài bắt buộc.

**Windows 10/11: CHƯA CHẠY** (chưa có máy Windows kết nối; KIEM_TRA_MAY.ps1 chưa được chạy ở đâu).

Nhóm bài mới ở 0.1.2 (ngoài các bài của 0.1.1):
- P0 media tham chiếu: tệp HLS và ffconcat đội lốt .mp4 bị từ chối, không truy cập mạng/tệp ngoài (protocol whitelist file + danh sách container).
- P0 ID: thêm ID có xuống dòng, tab, kiểu số/None/list/dict/bool; màu có xuống dòng/kiểu số; schema=True, fps=30.0, khóa lạ trong format, ID trùng khác hoa thường, ký tự điều khiển trong caption, budget 0.0.
- P1 hàng đợi: 2 tiến trình thật cùng nhận 1 job → đúng 1; worker mất lease dừng trong < 10 s và không ghi đè; nhịp tim giữ lease khi bước kéo dài hơn lease; khôi phục quá 3 lần → failed; job lỗi được đưa lại hàng đợi khi gửi lại cùng nội dung; CSDL 0.1.0 có job dở → đánh dấu failed an toàn.
- P1 duyệt/QA: câu đã duyệt chỉ miễn đúng vị trí, cụm lặp khác vẫn bị bắt; hashtag + caption.txt được quét; tiêu đề ảnh bìa dài tự thu nhỏ, quá dài báo lỗi không cắt.
- P1 CLI: lô CSV có dòng lỗi (ảnh không tồn tại, số giây sai) vẫn chạy các dòng còn lại và báo lỗi từng dòng.
