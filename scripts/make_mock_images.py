"""Mock photos for trying photo input (docs/design.md 5-3). Drawn, not photographed: no real logo, no personal data,
watermarked '모의 이미지 · 실제 제품 사진 아님'. Run: uv run --with pillow python scripts/make_mock_images.py

- fixtures/images/mock_rx_bag_coumadin.png  pharmacy medicine bag, 쿠파린정5mg 7일분 (made-up pharmacy, no patient name)
- fixtures/images/mock_rx_bag_synthroid.png  same bag, 씬지로이드정0.1mg 30일분 아침 식전 (video shot 5)
- fixtures/images/mock_label_hongsam_mild.png  supplement label; name / maker / amount from the DB record 2015000215265
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "fixtures" / "images"
FONT = "C:/Windows/Fonts/malgun.ttf"
BOLD = "C:/Windows/Fonts/malgunbd.ttf"


def font(size, bold=False):
    try:
        return ImageFont.truetype(BOLD if bold else FONT, size)
    except OSError:
        return ImageFont.truetype(FONT, size)


def watermark(img):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(26, True)
    for y in range(40, img.size[1], 170):
        d.text((20, y), "모의 이미지 · 실제 제품 사진 아님", font=f, fill=(200, 30, 30, 70))
    d.rectangle([0, img.size[1] - 34, img.size[0], img.size[1]], fill=(200, 30, 30, 210))
    d.text((12, img.size[1] - 31), "모의 이미지 · 실제 제품 사진 아님 (데모용 그림)", font=font(18, True), fill="white")
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def rx_bag(pharmacy="바른약국(가상)", made="2026-12-09", days="7일분", drug="쿠파린정5밀리그램",
           ingredient="(와파린나트륨)", dose="1정   1회   7일", how="복용: 저녁 식후 30분",
           guide=("복약지도: 정해진 시간에 드세요.", "1주 뒤 피검사(INR)를 받으세요.",
                  "다른 약·영양제를 드시기 전 약사와 상의하세요.")):
    img = Image.new("RGB", (560, 640), "#f7f4ea")
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 540, 600], outline="#3b6e4f", width=4)
    d.rectangle([20, 20, 540, 90], fill="#3b6e4f")
    d.text((40, 34), "약 봉 투", font=font(30, True), fill="white")
    d.text((330, 44), pharmacy, font=font(20), fill="white")
    y = 115
    rows = [("성 명", "○○○ (가림)"), ("조제일자", made), ("투약일수", days)]
    for k, v in rows:
        d.text((44, y), k, font=font(20, True), fill="#333")
        d.text((170, y), v, font=font(20), fill="#111")
        y += 38
    d.line([40, y + 6, 520, y + 6], fill="#999", width=2)
    y += 24
    d.text((44, y), "약 이름", font=font(18, True), fill="#555")
    d.text((330, y), "1회   1일   일수", font=font(18, True), fill="#555")
    y += 34
    d.text((44, y), drug, font=font(24, True), fill="#111")
    d.text((44, y + 32), ingredient, font=font(18), fill="#333")
    d.text((330, y + 4), dose, font=font(22), fill="#111")
    y += 90
    d.text((44, y), how, font=font(22, True), fill="#8a3b12")
    y += 44
    for line in guide:
        d.text((44, y), line, font=font(19), fill="#222")
        y += 32
    return watermark(img)


def rx_bag_synthroid():
    return rx_bag(pharmacy="온누리약국(가상)", made="2026-12-01", days="30일분", drug="씬지로이드정0.1mg",
                  ingredient="(레보티록신나트륨수화물)", dose="1정   1회  30일", how="복용: 아침 식전(공복)",
                  guide=("복약지도: 아침 공복에 물과 함께 드세요.", "철분·칼슘제와는 4시간 띄워 드세요.",
                         "다른 약·영양제를 드시기 전 약사와 상의하세요."))


def hongsam_label():
    img = Image.new("RGB", (560, 680), "#fbf7f2")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 560, 150], fill="#6b1f1f")
    d.text((30, 22), "홍삼정 에브리타임 마일드", font=font(32, True), fill="#f3e3c3")
    d.text((30, 78), "건강기능식품 · 10mL × 30포", font=font(20), fill="#f3e3c3")
    d.text((30, 110), "(그림: 실제 상자 디자인·로고 아님)", font=font(15), fill="#e8cfa8")
    y = 175
    d.text((30, y), "영양·기능정보 (1일 섭취량 1포당)", font=font(22, True), fill="#222")
    y += 40
    d.rectangle([30, y, 530, y + 90], outline="#444", width=2)
    d.text((44, y + 12), "진세노사이드 Rg1, Rb1 및 Rg3의 합", font=font(20), fill="#111")
    d.text((44, y + 48), "7.7 mg", font=font(24, True), fill="#111")
    y += 120
    d.text((30, y), "섭취방법: 1일 1회, 1회 1포(10mL)를 섭취하십시오.", font=font(18), fill="#222")
    y += 44
    d.text((30, y), "섭취 시 주의사항", font=font(19, True), fill="#222")
    for line in ["· 의약품(당뇨치료제, 혈액항응고제) 복용 시 섭취에 주의", "· 이상사례 발생 시 섭취를 중단하고 전문가와 상담"]:
        y += 32
        d.text((30, y), line, font=font(17), fill="#333")
    y += 56
    d.text((30, y), "제조원: (주)한국인삼공사", font=font(19), fill="#222")
    d.text((30, y + 32), "품목제조신고번호: 2015000215265", font=font(19), fill="#222")
    return watermark(img)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, make in [("mock_rx_bag_coumadin.png", rx_bag), ("mock_rx_bag_synthroid.png", rx_bag_synthroid), ("mock_label_hongsam_mild.png", hongsam_label)]:
        p = OUT / name
        make().save(p, optimize=True)
        print(p.name, p.stat().st_size)
