# Quán có THỰC ĐƠN & GIÁ GIẢ LẬP

_Tự sinh bởi `test_data/sync_places.py` lúc 10/12/2026 05:42, đừng sửa tay file này._

Tổng 137 quán (OSM + Google Maps): **137 quán còn giả lập**, 0 quán đã có thực đơn thật.

Tên quán, toạ độ và địa chỉ là **thật**. Thực đơn và giá là **giả lập**: suy từ tên/loại quán,
mỗi món ≤ 75.000đ, giá lệch ±5k giữa các quán. Rating = 0 (chưa có review).

## Khi có thực đơn thật

1. Mở `test_data/real_menus.json` và thêm vào `menus`, dùng khoá là **source_ref** ở bảng dưới:
   ```json
   "menus": {
     "gmaps:1a2b3c4d5e": [
       {"name": "Bún bò Huế", "price": 40000, "ingredients": ["bún", "thịt bò", "giò heo", "mắm ruốc"]},
       {"name": "Bún bò chả cua", "price": 45000, "ingredients": ["bún", "thịt bò", "chả cua"]}
     ]
   }
   ```
   `ingredients` nên điền đủ: hệ thống dùng nó để lọc dị ứng và món chay.
2. Chạy `PYTHONUTF8=1 .venv/Scripts/python test_data/sync_places.py` trong `backend-python`.
3. Quán đó giữ nguyên ID (review, lượt lưu không mất). Món giả lập bị **ẩn** (is_available=0, không xoá),
   món thật được thêm, giá min/max của quán cập nhật theo. Quán tự biến khỏi danh sách này.

Cách khác: nhập món qua app (đóng góp thực đơn / quét menu). Lần chạy sync sau thấy quán có món lạ
(ngoài bộ giả lập) sẽ tự coi là thực đơn thật và không giả lập đè lên nữa. Khi đó nên tự ẩn
các món giả lập còn lại của quán đó.

## Cơ sở Quận 5 (Nguyễn Văn Cừ): 106 quán

| ID | Quán | Địa chỉ | source_ref | Nguồn | Món giả lập |
|---|---|---|---|---|---|
| 608 | 7 Tèo - bánh cuốn, cơm gà xối mỡ, cơm trưa | 602/36 Điện Biên Phủ, TP.HCM | `gmaps:07b13b3f98` | Google Maps | Bánh cuốn chả lụa 29k, Cơm gà xối mỡ 43k, Cơm gà luộc 44k |
| 567 | A Priori Coffee House | 11 Hẻm 449 Sư Vạn Hạnh, TP.HCM | `node/13528692501` | OSM | Cà phê sữa đá 27k, Bạc xỉu 30k, Sinh tố bơ 36k, Trà đào cam sả 43k |
| 548 | Ba Xa Ch | 178/4 Đường Pasteur, TP.HCM | `node/11909342969` | OSM | Trà sữa trân châu 30k, Trà đào cam sả 36k |
| 614 | Bánh canh cua Bà Ba | 84/6 Nguyễn Biểu, TP.HCM | `gmaps:1fdc1ae57d` | Google Maps | Bánh canh cua 49k, Bánh canh ghẹ 64k |
| 558 | Bánh Canh Ghẹ Hẻm Mát | 89/3 Hẻm 89 Nguyễn Trãi, TP.HCM | `node/12767970949` | OSM | Bánh canh cua 40k, Bánh canh ghẹ 64k |
| 561 | Bánh Cuốn Nóng Hào Hoa | 177/1 Hẻm 177 Lý Tự Trọng, TP.HCM | `node/12878285648` | OSM | Bánh cuốn chả lụa 26k |
| 602 | Bánh Mì Xíu Mại Brother's | 141/4 Bàn Cờ, TP.HCM | `gmaps:efef6ea3e6` | Google Maps | Bánh mì ốp la 16k, Bánh mì thịt 16k |
| 565 | Bề Bề Nội - Hương Vị Hà Nội Xưa | 63/5 Hẻm 63 Pasteur, TP.HCM | `node/13294837801` | OSM | Bún riêu cua 40k |
| 529 | Bếp Bà Mập | M2-002 M2-002 Chung cư Số 1 Tôn Thất Thuyết, Phường 1, Quận 4, TP.HCM | `node/5738254414` | OSM | Canh chua cá 33k, Cơm gà kho gừng 38k, Bún thịt nướng 41k, Cơm sườn nướng 43k |
| 563 | Bếp Chay An Nhiên Viên | Hẻm gần Cao Thắng, TP.HCM | `node/13138020239` | OSM | Cơm chay thập cẩm 25k, Bún chay 33k, Mì xào chay 38k |
| 543 | Bep Me In | Hẻm gần Ký Con, TP.HCM | `node/10694753745` | OSM | Canh chua cá 31k, Cơm gà kho gừng 39k, Bún thịt nướng 41k, Cơm sườn nướng 43k |
| 547 | Bếp Mẹ Ỉn | 136/9 Lê Thánh Tôn, TP.HCM | `node/11616168569` | OSM | Canh chua cá 33k, Bún thịt nướng 36k, Cơm gà kho gừng 37k, Cơm sườn nướng 40k |
| 577 | Bò Né Thanh Tuyền | 6 Hẻm 20 Nguyễn Trường Tộ, TP.HCM | `way/1042838319` | OSM | Bò né 51k |
| 593 | Bún bò Bồn nước - Chung cư Nguyễn Thiện Thuật | 575/53 Điện Biên Phủ, TP.HCM | `gmaps:051bf33af4` | Google Maps | Bún bò Huế 44k, Bún bò giò heo 50k |
| 591 | Bún Bò Huế Cô Ân | 331/10 Nguyễn Thiện Thuật, TP.HCM | `gmaps:8ea0e3c1ce` | Google Maps | Bún bò Huế 47k, Bún bò giò heo 54k |
| 594 | Bún Bò Nhà 1994 | 491/24/15 Đường Nguyễn Đình Chiểu, TP.HCM | `gmaps:127a08d446` | Google Maps | Bún bò Huế 45k, Bún bò giò heo 48k |
| 592 | Bún Bò O Huế | 290/80 Lý Thái Tổ, TP.HCM | `gmaps:4a1c0caeed` | Google Maps | Bún bò Huế 42k, Bún bò giò heo 47k |
| 574 | Bún Mắm Cô Bình | Đường Nguyễn Trãi, TP.HCM | `node/14167985562` | OSM | Bún mắm 51k |
| 612 | Bún Riêu - Canh Bún Thảo | 174/42/5 Nguyễn Thiện Thuật, TP.HCM | `gmaps:864c3782e0` | Google Maps | Bún riêu cua 38k |
| 613 | Bún Riêu Bà Gái | 198/44 Nguyễn Duy Dương, TP.HCM | `gmaps:0b7b87e09a` | Google Maps | Bún riêu cua 38k |
| 611 | Bún riêu chị Hoa | 353/21 Nguyễn Duy Dương, TP.HCM | `gmaps:d432ea3b5b` | Google Maps | Bún riêu cua 42k |
| 584 | Bún Tám Nga | 80/24 Đường Lê Hồng Phong, TP.HCM | `way/1533417485` | OSM | Bún thịt nướng 36k, Cơm gà kho gừng 37k, Canh chua cá 40k, Cơm sườn nướng 42k |
| 521 | Cà Phê Acoustic | Ngô Thời Nhiệm, TP.HCM | `node/714567078` | OSM | Cà phê sữa đá 26k, Bạc xỉu 27k, Trà đào cam sả 34k, Sinh tố bơ 35k |
| 528 | Cà Phê F.r.i.e.n.d.s | 24/8 Hẻm Thủ Khoa Huân, TP.HCM | `node/5290098121` | OSM | Bánh flan 12k, Bánh bông lan trứng muối 29k |
| 523 | Cà Phê Nguyễn Hoàng | Hẻm gần Lê Thánh Tôn, TP.HCM | `node/4133670092` | OSM | Cà phê sữa đá 22k, Bạc xỉu 24k, Trà đào cam sả 36k, Sinh tố bơ 37k |
| 571 | Cà phê Nha | 385E3 Hẻm 385 Đường Nguyễn Trãi, TP.HCM | `node/13913454078` | OSM | Cà phê sữa đá 23k, Bạc xỉu 27k, Trà đào cam sả 37k, Sinh tố bơ 43k |
| 526 | Cà Phê Vee Ayy | 35/15 Hẻm 37 Trần Ðình Xu, TP.HCM | `node/5049432115` | OSM | Cà phê sữa đá 30k, Bạc xỉu 34k, Trà đào cam sả 36k, Sinh tố bơ 38k |
| 525 | Cà Phê Xì Gòn Phố | 796/19 Sư Vạn Hạnh, TP.HCM | `node/4886670021` | OSM | Bánh flan 12k, Bánh bông lan trứng muối 22k, Phở bò viên 36k, Phở gà 40k, Phở bò tái 49k |
| 531 | Cafe Chất | Hẻm gần Nguyễn Khoái, TP.HCM | `node/6388617474` | OSM | Bạc xỉu 24k, Cà phê sữa đá 24k, Sinh tố bơ 36k, Trà đào cam sả 41k |
| 573 | Caztus Ice Blended | 153/11A Hẻm 153 Nguyễn Thị Minh Khai, TP.HCM | `node/14141553921` | OSM | Cà phê sữa đá 23k, Bạc xỉu 33k, Sinh tố bơ 35k, Trà đào cam sả 38k |
| 522 | Central Parc Bánh Mì | Pasteur, TP.HCM | `node/2176976131` | OSM | Bánh mì ốp la 22k, Bánh mì thịt 22k |
| 557 | Chay Bodhi | 8 Hẻm 14 Kỳ Đồng, TP.HCM | `node/12658292848` | OSM | Bún chay 25k, Cơm chay thập cẩm 32k, Mì xào chay 40k |
| 628 | Chè 69 - Santorini Coffee & Dessert | 433/16 Sư Vạn Hạnh, TP.HCM | `gmaps:4b3c54824d` | Google Maps | Chè đậu xanh 15k, Chè Thái 29k |
| 629 | Chè Chú Quang | Hẻm 242 Nguyễn Thiện Thuật, TP.HCM | `gmaps:094949473b` | Google Maps | Chè đậu xanh 15k, Chè Thái 28k |
| 553 | Chè Cô Có | 19 Hẻm 51 Hồ Thị Kỷ, TP.HCM | `node/12499995979` | OSM | Chè đậu xanh 17k, Chè Thái 30k |
| 627 | Chè Hồng Nhung | 384/54d Lý Thái Tổ, TP.HCM | `gmaps:9433964259` | Google Maps | Chè đậu xanh 16k, Chè Thái 30k |
| 586 | Chuchu | 431/19 Đường Phan Văn Trị, TP.HCM | `way/1543936736` | OSM | Canh chua cá 32k, Cơm sườn nướng 38k, Bún thịt nướng 40k, Cơm gà kho gừng 43k |
| 626 | Cô An- Chè Khúc Bạch & Ăn Vặt | 189/1 Lý Thái Tổ, TP.HCM | `gmaps:6e1695d93f` | Google Maps | Chè đậu xanh 14k, Chè Thái 21k |
| 559 | Cô Ba Ân - Cao Lầu Hội An | 387/12 Cách Mạng Tháng Tám, TP.HCM | `node/12813231586` | OSM | Canh chua cá 31k, Cơm gà kho gừng 36k, Cơm sườn nướng 41k, Bún thịt nướng 45k |
| 549 | Cô Tuyêt | Hẻm 335 Điện Biên Phủ, TP.HCM | `node/12328816301` | OSM | Xúc xích chiên 16k, Khoai tây chiên 29k, Gà rán giòn 40k |
| 615 | Cơm bình dân 25K | 377/22 Cách Mạng Tháng Tám, TP.HCM | `gmaps:1a1263c27e` | Google Maps | Canh chua cá 31k, Bún thịt nướng 35k, Cơm gà kho gừng 39k, Cơm sườn nướng 43k |
| 607 | Cơm gà Phú Yên Ngoại 9 | 402/49 An Dương Vương, TP.HCM | `gmaps:6a514c310e` | Google Maps | Cơm gà luộc 37k, Cơm gà xối mỡ 43k |
| 605 | Cơm Gà Ta Phú Yên Cô Vân | 193/5 Bà Hạt, TP.HCM | `gmaps:7f922519e4` | Google Maps | Cơm gà luộc 36k, Cơm gà xối mỡ 42k |
| 606 | Cơm Gà Thanh Phát | Hẻm 251 Nguyễn Thiện Thuật, TP.HCM | `gmaps:59796af20b` | Google Maps | Cơm gà xối mỡ 44k, Cơm gà luộc 45k |
| 609 | Cơm gà xối mỡ Cô ba | 16/72/3 Nguyễn Thiện Thuật, TP.HCM | `gmaps:4fb1e41ca2` | Google Maps | Cơm gà xối mỡ 38k, Cơm gà luộc 39k |
| 527 | Cơm Tấm 419 | Hẻm gần An Dương Vương, TP.HCM | `node/5121406322` | OSM | Cơm tấm sườn 45k, Cơm tấm sườn bì chả 55k |
| 616 | Cơm tấm bình dân | 16/59 Nguyễn Thiện Thuật, TP.HCM | `gmaps:c2490a70a3` | Google Maps | Cơm tấm sườn 45k, Cơm tấm sườn bì chả 55k |
| 545 | Dinh Độc Lập Cafe | Hẻm gần Nguyễn Du, TP.HCM | `node/11056307307` | OSM | Cà phê sữa đá 20k, Bạc xỉu 25k, Trà đào cam sả 36k, Sinh tố bơ 44k |
| 552 | Đảo Space | 137/2 Đường Cống Quỳnh, TP.HCM | `node/12458578633` | OSM | Cà phê sữa đá 27k, Bạc xỉu 31k, Trà đào cam sả 42k, Sinh tố bơ 44k |
| 575 | Every Half Coffee Roasters - Võ Thị Sáu | 232/23 Võ Thị Sáu, TP.HCM | `node/14197431167` | OSM | Cà phê sữa đá 21k, Bạc xỉu 32k, Trà đào cam sả 37k, Sinh tố bơ 40k |
| 578 | Galaxy Tường Lam | 520/35 Đường Ngô Gia Tự, TP.HCM | `way/1444550332` | OSM | Bạc xỉu 25k, Cà phê sữa đá 30k, Trà đào cam sả 37k, Sinh tố bơ 38k |
| 597 | Gánh mưu sinh (hủ tiếu sáng dì 7) | 724/28 Tổ 39 Khu phố 3, TP.HCM | `gmaps:b24a308a5f` | Google Maps | Hủ tiếu nam vang 44k, Hủ tiếu sườn 53k |
| 536 | Gỏi cuốn Ngon Ngon | 322/15 Đường An Dương Vương, TP.HCM | `node/6646675191` | OSM | Bò bía 16k, Gỏi cuốn tôm thịt 24k |
| 603 | Great Banh Mi | 634/13 Sư Vạn Hạnh, TP.HCM | `gmaps:84ddddfdf4` | Google Maps | Bánh mì thịt 17k, Bánh mì ốp la 22k |
| 533 | Hạt Cafe Quán | Hẻm gần Bến Vân Đồn, TP.HCM | `node/6388617839` | OSM | Cà phê sữa đá 21k, Bạc xỉu 29k, Trà đào cam sả 41k, Sinh tố bơ 44k |
| 550 | Hồ Thị Kỷ | Hẻm gần Hồ Thị Kỷ, TP.HCM | `node/12328816501` | OSM | Xúc xích chiên 19k, Khoai tây chiên 24k, Gà rán giòn 37k |
| 546 | HolaFresh Nguyễn Đình Chiểu | 361/1A Nguyễn Đình Chiểu, TP.HCM | `node/11068177923` | OSM | Xúc xích chiên 21k, Khoai tây chiên 25k, Gà rán giòn 40k |
| 551 | Hom Nay Cafe | Hẻm gần Nguyễn Công Trứ, TP.HCM | `node/12344428048` | OSM | Cà phê sữa đá 23k, Bạc xỉu 29k, Trà đào cam sả 41k, Sinh tố bơ 43k |
| 576 | Hủ Tiêu Chay Mỹ Tho Chị Ba | Hẻm gần Phạm Viết Chánh, TP.HCM | `node/14280377374` | OSM | Bún chay 26k, Cơm chay thập cẩm 31k, Mì xào chay 33k |
| 601 | Hủ Tiếu Cô Châu | 242/61/2A Nguyễn Thiện Thuật, TP.HCM | `gmaps:4451be8062` | Google Maps | Hủ tiếu nam vang 42k, Hủ tiếu sườn 52k |
| 596 | Hủ tiếu cô Hương | 384/81b Lý Thái Tổ, TP.HCM | `gmaps:683252f284` | Google Maps | Hủ tiếu nam vang 44k, Hủ tiếu sườn 52k |
| 580 | Hủ Tiếu Liên | 13 Hẻm 103 Hồ Thị Kỷ, TP.HCM | `way/1461456034` | OSM | Hủ tiếu nam vang 46k, Hủ tiếu sườn 55k |
| 600 | Hủ tiếu mì hẻm | 433/11 Sư Vạn Hạnh, TP.HCM | `gmaps:132c5db3b6` | Google Maps | Mì cay 41k, Mì xào bò 45k, Mì hoành thánh 45k, Hủ tiếu sườn 49k, Hủ tiếu nam vang 49k |
| 599 | hủ tiếu ông | 650/6B Điện Biên Phủ, TP.HCM | `gmaps:2ff189eb33` | Google Maps | Hủ tiếu nam vang 40k, Hủ tiếu sườn 46k |
| 569 | Jayu | Hẻm gần Trương Định, TP.HCM | `node/13542358762` | OSM | Bạc xỉu 29k, Cà phê sữa đá 29k, Sinh tố bơ 41k, Trà đào cam sả 44k |
| 541 | Kalf Coffee & Tea | 178/15B Pasteur, TP.HCM | `node/10208698771` | OSM | Trà sữa trân châu 32k, Trà đào cam sả 40k |
| 544 | Le Mékong | Hẻm gần Trần Quốc Thảo, TP.HCM | `node/10752401490` | OSM | Cơm sườn nướng 35k, Canh chua cá 36k, Cơm gà kho gừng 37k, Bún thịt nướng 41k |
| 579 | Lục Diệp | 149/19 Đường Nguyễn Tri Phương, TP.HCM | `way/1456717152` | OSM | Canh chua cá 35k, Cơm gà kho gừng 40k, Cơm sườn nướng 44k, Bún thịt nướng 45k |
| 581 | Mai Phương | 129/14 Đường Nguyễn Trãi, TP.HCM | `way/1468140263` | OSM | Cà phê sữa đá 26k, Bạc xỉu 27k, Sinh tố bơ 39k, Trà đào cam sả 43k |
| 582 | Mai Thanh | 349/8 Đường Nguyễn Trãi, TP.HCM | `way/1531436948` | OSM | Cà phê sữa đá 26k, Bạc xỉu 28k, Sinh tố bơ 39k, Trà đào cam sả 42k |
| 554 | Mì Xào Thanh Phát | Hẻm gần Đường Nguyễn Thiện Thuật, TP.HCM | `node/12503302172` | OSM | Mì hoành thánh 38k, Mì cay 43k, Mì xào bò 47k |
| 585 | Nanbiri.sg | 4/7 Đường Xóm Chỉ, TP.HCM | `way/1536918522` | OSM | Cà phê sữa đá 29k, Bạc xỉu 33k, Trà đào cam sả 34k, Sinh tố bơ 39k |
| 562 | Nhà Tú | Hẻm gần Bà Huyện Thanh Quan, TP.HCM | `node/13061276101` | OSM | Canh chua cá 31k, Cơm gà kho gừng 40k, Bún thịt nướng 42k, Cơm sườn nướng 45k |
| 570 | Nyna | Hẻm gần Nguyễn Trãi, TP.HCM | `node/13754786002` | OSM | Cà phê sữa đá 26k, Bạc xỉu 30k, Sinh tố bơ 35k, Trà đào cam sả 44k |
| 619 | Osan Food | 207/37a 3 Tháng 2, TP.HCM | `gmaps:eeed94a85a` | Google Maps | Canh chua cá 31k, Bún thịt nướng 35k, Cơm sườn nướng 35k, Cơm gà kho gừng 38k |
| 539 | Phở Muslim | Hẻm gần Trần Hưng Đạo, TP.HCM | `node/7041626589` | OSM | Phở bò viên 38k, Phở gà 43k, Phở bò tái 48k |
| 595 | Phở Thanh Lộc | 165/4 3 Tháng 2, TP.HCM | `gmaps:00d031406a` | Google Maps | Phở gà 37k, Phở bò viên 38k, Phở bò tái 42k |
| 604 | Phón Ký - Cơm Gà Xối Mỡ & Cơm Gà Mắm Tỏi | 633/9 Điện Biên Phủ, TP.HCM | `gmaps:1b390bdfda` | Google Maps | Cơm gà xối mỡ 40k, Cơm gà luộc 44k |
| 532 | Quán 003 | Hẻm gần Bến Vân Đồn, TP.HCM | `node/6388617835` | OSM | Canh chua cá 33k, Cơm sườn nướng 37k, Bún thịt nướng 43k, Cơm gà kho gừng 44k |
| 534 | Quán Ăn Hoàng Lan | Hẻm 486 Vĩnh Viễn, TP.HCM | `node/6520653687` | OSM | Bún thịt nướng 36k, Cơm sườn nướng 37k, Canh chua cá 40k, Cơm gà kho gừng 44k |
| 610 | Quán Bích - canh bún giò heo, bún riêu ốc | 251/7 Nguyễn Thiện Thuật, TP.HCM | `gmaps:73c486ab22` | Google Maps | Bún riêu cua 38k, Ốc len xào dừa 56k, Ốc hương xào bơ 71k |
| 530 | Quán Cà Phê Cheo Leo | Hẻm gần Nguyễn Đình Chiểu, TP.HCM | `node/6215109985` | OSM | Cà phê sữa đá 26k, Bạc xỉu 31k, Sinh tố bơ 39k, Trà đào cam sả 41k |
| 537 | Quán Chay Chị Củ | 4/7 Đường Trần Ðình Xu, TP.HCM | `node/6690830385` | OSM | Cơm chay thập cẩm 25k, Bún chay 31k, Mì xào chay 36k |
| 630 | Quán Chè 163/29 | 163/25/14 Tô Hiến Thành, TP.HCM | `gmaps:58a8e462f7` | Google Maps | Chè đậu xanh 16k, Chè Thái 24k |
| 617 | Quán cơm bình dân | 35/19A Trần Đình Xu, TP.HCM | `gmaps:7a20243f6c` | Google Maps | Canh chua cá 39k, Cơm sườn nướng 39k, Cơm gà kho gừng 41k, Bún thịt nướng 43k |
| 556 | Qúan Cơm Chay Phúc Ấn An Gia | 3 Hẻm 163/21 Tô Hiến Thành, TP.HCM | `node/12646947646` | OSM | Bún chay 28k, Cơm chay thập cẩm 30k, Mì xào chay 40k |
| 524 | Quán Cơm Đo Đo | 10/14 Hẻm 2 Lương Hữu Khanh, TP.HCM | `node/4213319189` | OSM | Cơm gà kho gừng 36k, Cơm sườn nướng 37k, Canh chua cá 39k, Bún thịt nướng 43k |
| 618 | Quán Cơm Vạn Hạnh | 839/8 Lê Hồng Phong, TP.HCM | `gmaps:13c47bce42` | Google Maps | Cơm gà kho gừng 36k, Bún thịt nướng 39k, Canh chua cá 39k, Cơm sườn nướng 44k |
| 598 | Quán Hủ Tiếu Nam Vang Thành Đạt | 740/2 Sư Vạn Hạnh, TP.HCM | `gmaps:a7b730499a` | Google Maps | Hủ tiếu sườn 46k, Hủ tiếu nam vang 49k |
| 540 | Quán Làng Ốc - Dương Bá Trạc | Trong hẻm, TP.HCM | `node/9584673033` | OSM | Ốc len xào dừa 59k, Ốc hương xào bơ 74k |
| 538 | Quán Mèo Mập | 51/9A Cao Thắng, TP.HCM | `node/6959713185` | OSM | Bún thịt nướng 39k, Canh chua cá 39k, Cơm gà kho gừng 41k, Cơm sườn nướng 45k |
| 535 | Quán Ốc Chị Hồng | Hẻm 210 CMTT, TP.HCM | `node/6646212286` | OSM | Ốc len xào dừa 60k, Ốc hương xào bơ 67k |
| 542 | Rau Ơi | 55/15 Le Thi Hong Gam, TP.HCM | `node/10692906351` | OSM | Bún thịt nướng 36k, Cơm sườn nướng 36k, Canh chua cá 37k, Cơm gà kho gừng 38k |
| 572 | RingRing Artisan Gelato | 28 Hẻm 233 Nguyễn Trãi, TP.HCM | `node/13951468701` | OSM | Kem chuối 14k, Kem dừa 25k |
| 583 | Speit | 349/16 Đường Nguyễn Trãi, TP.HCM | `way/1531591170` | OSM | Canh chua cá 33k, Bún thịt nướng 35k, Cơm gà kho gừng 35k, Cơm sườn nướng 37k |
| 568 | Tàu Hủ Chà Neo | 458/109 Đường 3 Tháng 2, TP.HCM | `node/13534051304` | OSM | Trà sữa trân châu 27k, Trà đào cam sả 39k |
| 564 | The Joi Factory | Hẻm gần Nguyễn Trãi, TP.HCM | `node/13272234765` | OSM | Canh chua cá 35k, Cơm gà kho gừng 35k, Cơm sườn nướng 43k, Bún thịt nướng 44k |
| 555 | The Thousand Beans | Hẻm gần Nguyễn Ngọc Lộc, TP.HCM | `node/12550759028` | OSM | Bạc xỉu 26k, Cà phê sữa đá 27k, Trà đào cam sả 37k, Sinh tố bơ 43k |
| 560 | Tiệm Chay Mộc Lâm Duyên | D9 Hẻm 212B Nguyễn Trãi, TP.HCM | `node/12839797359` | OSM | Cơm chay thập cẩm 31k, Bún chay 35k, Mì xào chay 36k |
| 622 | Tiệm Hằng Xôi-Chè | 384/65 Lý Thái Tổ, TP.HCM | `gmaps:7f4667bd2b` | Google Maps | Chè đậu xanh 19k, Xôi mặn 23k, Chè Thái 27k, Xôi gà 27k |
| 566 | Tu Li Ku Su | Hẻm gần Nguyễn Cư Trinh, TP.HCM | `node/13378303020` | OSM | Canh chua cá 31k, Bún thịt nướng 37k, Cơm sườn nướng 40k, Cơm gà kho gừng 44k |
| 621 | Xôi chè Lê Hồng Phong | 633/18/5 Lê Hồng Phong, TP.HCM | `gmaps:fb1624ba38` | Google Maps | Chè đậu xanh 15k, Xôi mặn 18k, Xôi gà 24k, Chè Thái 29k |
| 625 | Xôi Cô Hân | 134/3 Bùi Thị Xuân, TP.HCM | `gmaps:62da6900df` | Google Maps | Xôi mặn 20k, Xôi gà 20k |
| 624 | Xôi dì Chín chung cư Ấn Quang | Hẻm 193 Bà Hạt, TP.HCM | `gmaps:c26026153b` | Google Maps | Xôi gà 22k, Xôi mặn 23k |
| 623 | Xôi Vịt Khìa Nguyễn Thanh | 438/43a Lê Hồng Phong, TP.HCM | `gmaps:f7e9b6a341` | Google Maps | Xôi mặn 20k, Xôi gà 27k |
| 620 | Xù Food - Đồ Ăn Hàn Việt | 135/30 Trần Hưng Đạo, TP.HCM | `gmaps:5ebb2d0802` | Google Maps | Canh chua cá 32k, Cơm gà kho gừng 35k, Bún thịt nướng 39k, Cơm sườn nướng 42k |

## Làng Đại học (Thủ Đức / Dĩ An): 31 quán

| ID | Quán | Địa chỉ | source_ref | Nguồn | Món giả lập |
|---|---|---|---|---|---|
| 650 | Bánh Canh Cá Lóc - Ngô Dung | 96/10 Lê Văn Chí, Thủ Đức / Dĩ An | `gmaps:01cd06ec2c` | Google Maps | Bánh canh cua 42k, Bánh canh ghẹ 67k |
| 652 | Bánh Canh Quảng Bình | 36/36 Nguyễn An Ninh, Thủ Đức / Dĩ An | `gmaps:712c50e9bd` | Google Maps | Bánh canh cua 40k, Bánh canh ghẹ 66k |
| 641 | Bánh mì _ Xôi mặn ( KN_ since2003 ) | 185/82 Đ. Hai Bà Trưng, Thủ Đức / Dĩ An | `gmaps:743d4a5051` | Google Maps | Xôi mặn 21k, Bánh mì ốp la 21k, Bánh mì thịt 24k, Xôi gà 30k |
| 656 | Bánh xèo Quảng Ngãi | 109/52/8C Đ. Số 8, Thủ Đức / Dĩ An | `gmaps:3149d6b60a` | Google Maps | Bánh xèo tôm thịt 41k |
| 657 | Bánh Xèo Thảo Ú | 88/16 QL1K, Thủ Đức / Dĩ An | `gmaps:18f0518ae4` | Google Maps | Bánh xèo tôm thịt 35k |
| 635 | Bún bò cô Dung | Hẻm 82 Tổ 8, QL1K, Thủ Đức / Dĩ An | `gmaps:3e0e5dbab8` | Google Maps | Bún bò Huế 45k, Bún bò giò heo 55k |
| 634 | Bún bò Hoa Giấy | 109/36 Tổ 19, Thủ Đức / Dĩ An | `gmaps:3cb9bdbf9c` | Google Maps | Bún bò Huế 44k, Bún bò giò heo 49k |
| 647 | BÚN CHẢ HÀ NỘI U LÀ CHỜI | Hẻm 55 Tân Lập, Thủ Đức / Dĩ An | `gmaps:dc7de5d761` | Google Maps | Bún chả Hà Nội 47k |
| 587 | Caffe El libro | 73/1A Lê Văn Việt, Thủ Đức / Dĩ An | `node/4250209622` | OSM | Cà phê sữa đá 25k, Bạc xỉu 32k, Trà đào cam sả 41k, Sinh tố bơ 44k |
| 642 | Cơm chay Diệu Châu | 252/2/1 QL1K, Thủ Đức / Dĩ An | `gmaps:88513bed31` | Google Maps | Cơm chay thập cẩm 29k, Bún chay 33k, Mì xào chay 40k |
| 646 | CƠM GÀ BA SỐT | 40/6 Tổ 7, Thủ Đức / Dĩ An | `gmaps:04ffd819e8` | Google Maps | Cơm gà luộc 39k, Cơm gà xối mỡ 40k |
| 645 | Cơm Gà Phú Yên - Chợ Bình Triệu | 29/9b Đường Số 6, Thủ Đức / Dĩ An | `gmaps:4aadc5eed0` | Google Maps | Cơm gà xối mỡ 36k, Cơm gà luộc 44k |
| 644 | Cơm gà xối mỡ chiên mắm | 71/11 Tân Lập, Thủ Đức / Dĩ An | `gmaps:a4509d466d` | Google Maps | Cơm gà xối mỡ 44k, Cơm gà luộc 45k |
| 633 | CƠM TẤM 81 | 4/10 Đ. Hai Bà Trưng, Thủ Đức / Dĩ An | `gmaps:8dd1ae797a` | Google Maps | Cơm tấm sườn 45k, Cơm tấm sườn bì chả 47k |
| 631 | CƠM TẤM CÔ 3 | 769/5 Tân Hòa, Thủ Đức / Dĩ An | `gmaps:c9158ad13a` | Google Maps | Cơm tấm sườn 41k, Cơm tấm sườn bì chả 49k |
| 632 | Cơm Tấm Tấn Lộc Thọ Dĩ An | 121/5 Đ. Lương Định Của, Thủ Đức / Dĩ An | `gmaps:888e56c925` | Google Maps | Cơm tấm sườn 37k, Cơm tấm sườn bì chả 45k |
| 589 | Get Go | 18/19 Đường Hoàng Hữu Nam, Thủ Đức / Dĩ An | `node/11027668093` | OSM | Trà sữa trân châu 33k, Trà đào cam sả 39k |
| 639 | HỦ TIẾU GÕ | 226/16 Đ. Số 8, Thủ Đức / Dĩ An | `gmaps:fd2bd8b1cf` | Google Maps | Hủ tiếu nam vang 49k, Hủ tiếu sườn 51k |
| 588 | Iwans coffee & Tea | Hẻm gần Quảng Trường Sáng Tạo, Thủ Đức / Dĩ An | `node/4838067289` | OSM | Trà sữa trân châu 34k, Trà đào cam sả 40k |
| 640 | Lik Loaf (Bánh mì sourdough) | 186/10 QL1K, Thủ Đức / Dĩ An | `gmaps:cb28975e2a` | Google Maps | Bánh mì thịt 22k, Bánh mì ốp la 23k |
| 648 | Mì Cay, Bún Thái Nông Lâm | 984/32 Đỗ Mười, Thủ Đức / Dĩ An | `gmaps:7fab4f9638` | Google Maps | Mì hoành thánh 36k, Mì cay 41k, Mì xào bò 46k |
| 637 | Phở An | 58/15 Tô Vĩnh Diện, Thủ Đức / Dĩ An | `gmaps:110e458552` | Google Maps | Phở gà 35k, Phở bò viên 42k, Phở bò tái 43k |
| 638 | Phở Thu Hiền 2 | 33/8 QL1A, Thủ Đức / Dĩ An | `gmaps:2baa64a0ea` | Google Maps | Phở gà 38k, Phở bò tái 42k, Phở bò viên 43k |
| 636 | Quán Bún Bò Phở COCA (Bình Dân Siêu Ngon) | Hẻm 56 Đường số 6, Thủ Đức / Dĩ An | `gmaps:db2c0f9841` | Google Maps | Phở bò viên 35k, Bún bò Huế 43k, Phở gà 43k, Phở bò tái 44k, Bún bò giò heo 53k |
| 643 | Quán cơm chay 36 | 1/28A QL1A Tổ 3, Thủ Đức / Dĩ An | `gmaps:15c2b3f7e2` | Google Maps | Cơm chay thập cẩm 26k, Bún chay 28k, Mì xào chay 37k |
| 649 | Quán Cơm Sinh Viên | 4/15 Khu phố, Thủ Đức / Dĩ An | `gmaps:4c76e72f51` | Google Maps | Canh chua cá 32k, Cơm gà kho gừng 38k, Bún thịt nướng 39k, Cơm sườn nướng 39k |
| 655 | Tiệm trà Meow - trà sữa sạch | 16/14 Phùng Khắc Khoan, Thủ Đức / Dĩ An | `gmaps:0457d64c8e` | Google Maps | Trà sữa trân châu 34k, Trà đào cam sả 40k |
| 654 | TRÀ SỮA & COFFEE STAR MILK TEA | 39/4 Đ. Thống Nhất, Thủ Đức / Dĩ An | `gmaps:aa317a594b` | Google Maps | Trà đào cam sả 34k, Trà sữa trân châu 34k |
| 653 | Trà sữa Ta Cưa | 110/55 Trịnh Hoài Đức, Thủ Đức / Dĩ An | `gmaps:173165d7c4` | Google Maps | Trà sữa trân châu 26k, Trà đào cam sả 40k |
| 651 | Út Trang - Bánh canh Miền Tây | Hẻm 76 Lê Văn Chí, Thủ Đức / Dĩ An | `gmaps:717e44ad34` | Google Maps | Bánh canh cua 42k, Bánh canh ghẹ 69k |
| 590 | Xoài Coffee Èn Tea | 131/41/4 Khu Phố 1, đường số 6, Thủ Đức / Dĩ An | `node/13392660002` | OSM | Trà sữa trân châu 30k, Trà đào cam sả 39k |
