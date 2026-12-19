# AI VIDEO STUDIO PRO · bản lõi 0.1.0 (giai đoạn G0–G1)

Phần mềm dựng video trên Windows, giao diện tiếng Việt, chạy offline, **không cần API, không tốn phí**.

## Mở phần mềm (2 bước)
1. Cần **Python 3.11 trở lên** và **FFmpeg** trên máy (tệp `KIEM_TRA_MAY.bat` sẽ báo nếu thiếu).
2. Nhấp đúp **START_STUDIO.bat**. Lần đầu nó tự tạo môi trường riêng trong thư mục `.venv` (không đụng Python khác của máy, không cần quyền Admin).

## Kiểm tra máy và chạy bộ kiểm thử
Nhấp đúp **KIEM_TRA_MAY.bat**. Xong sẽ có 2 tệp trong `docs\`: `TEST_RUN_WINDOWS.txt` và `DOCTOR_WINDOWS.json`. Gửi 2 tệp này lại để Claude và ChatGPT nghiệm thu trên máy thật.

## Bản này làm được gì
- Studio: nhập tiêu đề, mỗi dòng kịch bản là một cảnh, chọn ảnh/video, nhạc nền → **BẮT ĐẦU SẢN XUẤT**.
- Xuất gói: `video.mp4` (H.264/AAC, 9:16 · 16:9 · 4:5 · 1:1, 30 fps), `subtitles.srt`, `thumbnail.png`, `caption.txt`, `qa_report.json`, `project_manifest.json`.
- Chuyển động ảnh (zoom, lia), phụ đề tiếng Việt, chuẩn âm lượng −14 LUFS.
- Kho tài sản: băm SHA256, chống trùng, giữ nguyên bản gốc (chỉ đọc), ghi trạng thái quyền sử dụng.
- Hàng đợi bền vững: tắt máy giữa chừng thì mở lại chạy tiếp, lỗi một video không chặn video khác, chống tạo trùng.
- Kiểm định tự động 12 mục (kích thước, FPS, thời lượng, lệch tiếng, khung đen, vỡ tiếng, phụ đề, **chặn giá/ưu đãi/công dụng sức khỏe chưa duyệt**, cảnh báo tài sản chưa rõ quyền).
- Cổng duyệt: video chỉ sang "đã duyệt" khi anh bấm duyệt; ghi hash video vào `approval.json`.
- Dòng lệnh: `python -m app doctor | demo | render manifest.json | batch danh_sach.csv | resume | approve <job> | jobs`.

## Chưa có trong bản này (theo lộ trình)
Nghiên cứu YouTube (G3), nhân vật Hải Yến, giọng anh Huy, khớp khẩu hình (G4), affiliate và doanh thu (G5), đóng gói EXE (G6), AI tạo video bằng GPU (G7). Không có chức năng đăng tự động.

## Dữ liệu
Lưu tại `%LOCALAPPDATA%\AIVideoStudioPro` (đổi bằng biến môi trường `AIVSP_HOME`). Mã nguồn không chứa khóa API hay mật khẩu.
