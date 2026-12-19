# PROJECT_STATE · AI VIDEO STUDIO PRO

- **Phiên bản:** 0.1.9 (G1.1), 19/12/2026, Claude Duet sửa lỗi phát hiện khi thử trên Windows thật của ChatGPT tại phiếu T-20261219-003.
- **Chuẩn đặc tả:** AI VIDEO STUDIO PRO – Hồ sơ kỹ thuật V1.0 (ChatGPT, 18/12/2026).
- **Đã xong + kiểm thử Linux (118/118, chạy từ đúng ZIP, cài sạch đúng phiên bản):** M01 tối thiểu, M05 manifest, M06 kho tài sản + quyền, M09 SRT, M10 dựng + thumbnail, M11 hàng loạt/khôi phục/thử lại/hủy, M12 QA + duyệt 2 lớp, M16 doctor + dựng thử.
- **Chưa kiểm thử trên Windows thật:** chờ chạy KIEM_TRA_MAY.ps1 trên máy anh Huy. Cú pháp PowerShell chưa được chạy thử ở đâu.
- **Chưa làm:** M02–M04, M07, M08, M13, M14, M15, EXE.
- **Giới hạn đã biết:** hiệu ứng mới có zoom/lia; chưa có timeline nhiều lớp; hủy có hiệu lực trong ≤1 s khi đang dựng.
- **Tiếp theo:** nghiệm thu Windows → G2.
- **Ngân sách đã dùng:** 0 đồng.
- **Giới hạn bảo mật đã biết:** kiểm liên kết được làm lại ngay trước/sau mỗi lần ghi, nhưng không chống được tiến trình độc hại chạy cùng tài khoản Windows cố tình đổi thư mục đúng khoảnh khắc giữa lần kiểm và lần ghi (TOCTOU). Chứng từ dạng mã tham chiếu chỉ được kiểm là có ghi; chứng từ dạng tệp được sao vào kho và kiểm hash.
