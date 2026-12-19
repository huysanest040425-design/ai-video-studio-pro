# TEST_REPORT · bản 0.1.1

**Linux (máy chủ của Claude):** Python 3.13.18 x64, FFmpeg 6.1.1, PySide6-Essentials 6.12.1, Pillow 13.0.0, pytest 9.1.1. Cài sạch vào venv mới bằng đúng phiên bản trong lock, chạy `python -m app selftest`: **45 passed, 0 failed, 0 skipped**, exit 0.
**Windows 10/11:** **CHƯA CHẠY** (chưa có máy Windows kết nối). Không suy đoán là đạt.

| Nhóm | Bài kiểm thử | Linux |
|---|---|---|
| T01 | doctor đủ điều kiện, dựng thử 1 s trong thư mục có dấu + khoảng trắng + dấu nháy đơn | ĐẠT |
| T03 | 4 tỉ lệ 9:16, 16:9, 4:5, 1:1; đủ 6 tệp; ffprobe đúng kích thước; giải mã toàn bộ không lỗi; độ to đạt | ĐẠT |
| T04 | trùng hash → 1 bản; nguồn không đổi | ĐẠT |
| Tài sản | file giả mạo ảnh/video bị từ chối; quyền ngoài danh mục bị từ chối; quyền thương mại cần chứng từ; bản lưu bị sửa được phát hiện và khôi phục | ĐẠT |
| P0 ID | 11 kiểu ID xấu (../, \\, CON, NUL, LPT1, rỗng, quá dài, có dấu, khoảng trắng, nháy) bị chặn cho cả dự án và cảnh | ĐẠT |
| P0 màu | 6 chuỗi màu độc hại/sai bị chặn | ĐẠT |
| Manifest | thời lượng 0, ngân sách ≠ 0, tài sản không tồn tại, id trùng/thiếu, fps lạ, khóa lạ, kiểu bool | ĐẠT |
| T06 | quyền "unknown" → chặn duyệt thương mại, vẫn cho duyệt kỹ thuật | ĐẠT |
| T07 | batch 5 job, 1 lỗi vĩnh viễn → 4 xong, 1 failed sau đúng 1 lần thử | ĐẠT |
| Chống trùng | cùng nội dung → 1 job; cùng project_id nội dung mới → job mới với bản chụp manifest riêng | ĐẠT |
| Nhận việc | 2 tiến trình cùng nhận 1 job → đúng 1 bên nhận | ĐẠT |
| T08 | mất điện giữa chừng → khôi phục; các bước đã xong giữ nguyên thời điểm + hash (không làm lại) | ĐẠT |
| Hủy | video 60 s, hủy sau 1,5 s → dừng trong < 5 s, trạng thái canceled | ĐẠT |
| Timeout | FFmpeg vượt 2 s bị dừng | ĐẠT |
| Thử lại | lỗi tạm thời → đúng 3 lần rồi failed | ĐẠT |
| T18 | giá/%/ưu đãi/"bồi bổ"/"tăng đề kháng" bị bắt; manifest tự ghi "approved_claims" bị bỏ qua; câu có chứng từ duyệt thì qua | ĐẠT |
| Duyệt | thiếu xác nhận/tên bị từ chối; sửa tệp sau duyệt → bản duyệt mất hiệu lực, không duyệt lại được | ĐẠT |
| SRT | tệp rỗng, sai mũi tên bị bắt; tệp chuẩn khớp từng cảnh | ĐẠT |
| Phụ đề dài | tự thu nhỏ; quá dài thì báo lỗi, không cắt chữ | ĐẠT |
| T17 | CSV tên có dấu, dòng "=cmd…" không bị thực thi | ĐẠT |
| CLI | QA đạt → exit 0; QA không đạt → exit 1; duyệt thiếu --xac-nhan → exit 1 | ĐẠT |
| Giọng | cảnh có giọng + chuẩn độ to | ĐẠT |
| GUI | mở giao diện (offscreen), chạy DEMO qua luồng nền tới 100%; không được skip | ĐẠT |
| T10 | cài + khởi động trên Windows | CHƯA CHẠY |
