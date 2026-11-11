# Ảnh và font

Ảnh dùng để minh họa đồ án, không phải ảnh chụp sản phẩm của một cửa hàng có thật. Lưu cục bộ nên trình duyệt không gửi request ảnh đến Unsplash khi chạy. Không dùng ảnh/logo từ MUJI hoặc UNIQLO.

Ảnh từ Unsplash theo [Unsplash License](https://unsplash.com/license). Các URL gốc để đối chiếu:

| File trong `public/images` | Nguồn |
|---|---|
| home.jpg | https://images.unsplash.com/photo-1600210492486-724fe5c67fb0 |
| story.jpg | https://images.unsplash.com/photo-1490312278390-ab64016e0aa9 |
| lamp.jpg | https://images.unsplash.com/photo-1507473885765-e6ed057f782c |
| mug.jpg | https://images.unsplash.com/photo-1514228742587-6b1558fcca3d |
| chair.jpg | https://images.unsplash.com/photo-1598300042247-d088f8ab3a91 |
| bag.jpg | https://images.unsplash.com/photo-1553062407-98eeb64c6a62 |
| vase.jpg (bộ gốm) | https://images.unsplash.com/photo-1578749556568-bc2c40e68b61 |
| notebook.jpg | https://images.unsplash.com/photo-1531346878377-a5be20888e57 |
| tray.jpg (tinh dầu) | https://images.unsplash.com/photo-1608571423902-eed4a5ad8108 |
| candle.jpg | https://images.unsplash.com/photo-1603006905003-be475563bc59 |

Tải lại bằng `python scripts/fetch-storefront-assets.py` từ gốc repo (cần mạng). Ảnh và placeholder đã có sẵn; không cần tải lại để build. Favicon, placeholder SVG và biểu tượng thương hiệu Mộc được viết cho project.

Font từ các npm package `@fontsource/be-vietnam-pro` và `@fontsource/lora`, tự đóng gói vào build; giấy phép OFL đi kèm package. Chỉ import các subset Latin/Vietnamese cần cho giao diện. Icon dùng `lucide-react`, giấy phép ISC đi kèm package.
