# AI VIDEO STUDIO PRO · bản 0.1.6 (G1.1)

Phần mềm dựng video trên Windows, giao diện tiếng Việt, chạy offline, **không cần API, 0 đồng**.

## Cài và kiểm tra máy (một lần)
1. Cần **Python 64-bit 3.11/3.12/3.13** (python.org) và **FFmpeg** (ví dụ `winget install Gyan.FFmpeg`). Thiếu thứ gì, bước 2 sẽ báo rõ.
2. Giải nén, chuột phải **KIEM_TRA_MAY.ps1** → *Run with PowerShell*. Không cần quyền Admin, không đổi chính sách hệ thống. Mỗi lần chạy cài môi trường mới, chỉ thay `.venv` cũ khi mọi kiểm tra đạt; lối tắt và báo cáo cũ được chuyển vào `docs\cu-<thời điểm>`.
3. Xong sẽ có `docs\SETUP_LOG.txt`, `docs\DOCTOR_WINDOWS.json`, `docs\TEST_REPORT.json`, `docs\TEST_RUN.txt`. Lối tắt **START_STUDIO.bat** chỉ được tạo khi kiểm tra máy và toàn bộ kiểm thử đều đạt.

## Mở phần mềm
Nhấp đúp **START_STUDIO.bat** (được tạo ở bước 2).

## Bản này làm được gì
- Studio: tiêu đề, mỗi dòng kịch bản là một cảnh, chọn ảnh/video, nhạc → **BẮT ĐẦU SẢN XUẤT**; nút Hủy dừng trong vài giây.
- Xuất gói: `video.mp4` (H.264/AAC, 9:16 · 16:9 · 4:5 · 1:1, 30 fps), `subtitles.srt`, `thumbnail.png`, `caption.txt`, `qa_report.json`, `project_manifest.json`.
- Kho tài sản: kiểm tra đúng là ảnh/video/âm thanh thật, SHA256, chống trùng, giữ bản gốc, phát hiện bản lưu bị sửa; quyền sử dụng theo danh mục cố định, quyền thương mại phải có chủ sở hữu + chứng từ (chọn tệp chứng từ có thật để phần mềm lưu và kiểm hash, hoặc ghi mã tham chiếu dạng `ref:số-hợp-đồng`; mã tham chiếu chỉ được kiểm là có ghi, người duyệt tự kiểm giấy tờ thật).
- Hàng đợi bền vững: nhận việc nguyên tử, nhịp tim, tắt máy giữa chừng thì chạy tiếp từ bước đã xong (kiểm hash), lỗi tạm thời thử lại tối đa 3 lần, lỗi một video không chặn video khác.
- Kiểm định tự động: kích thước, FPS, thời lượng, lệch tiếng, khung đen, độ to −14 LUFS và đỉnh thật ≤ −1 dBTP, phụ đề khớp từng cảnh, **chặn giá/ưu đãi/công dụng sức khỏe** chưa có chứng từ duyệt, cảnh báo tài sản chưa đủ quyền.
- Duyệt 2 lớp: duyệt kỹ thuật (nội bộ) và duyệt thương mại (cần đủ quyền); ghi hash cả gói, sửa tệp sau duyệt thì bản duyệt mất hiệu lực.
- Dòng lệnh: `python -m app doctor | demo | render manifest.json | batch danh_sach.csv | resume | jobs | selftest | approve <job> --nguoi-duyet "Tên" --xac-nhan`.

## Chưa có (theo lộ trình)
G2 mẫu quảng cáo sản phẩm thật · G3 YouTube · G4 Hải Yến, giọng anh Huy, khẩu hình · G5 affiliate/doanh thu · G6 EXE · G7 AI tạo video bằng GPU. Không có chức năng tự đăng bài.

## Dữ liệu
`%LOCALAPPDATA%\AIVideoStudioPro` (đổi bằng biến `AIVSP_HOME`). Không chứa khóa API hay mật khẩu.
