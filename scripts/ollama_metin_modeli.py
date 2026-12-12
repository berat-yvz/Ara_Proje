"""Gemma 4 E4B'nin görsel modülsüz (sadece metin) Ollama kopyasını oluşturur: gemma4-e4b-metin.

Neden: Hugging Face'ten çekilen Unsloth GGUF modeli görsel/ses projektörüyle (mmproj, ~1 GB) birlikte gelir ve
Ollama onu llama-server ile çalıştırır. Bu durumda model 5,7 GB yer kaplar, 6 GB GPU'ya ancak %56'sı sığar ve
kalanı CPU'da çalışır. CPU'daki kısım RAM'e bağımlı olduğundan 16 GB RAM'li laptopta bellek dolunca diske
sayfalanır ve hız 42 t/s'den 24 t/s'ye düşer (bkz. calisma_notlari.md 6.9).
Projektörsüz kopya Ollama'nın kendi gemma4 motorunda çalışır: 3,2 GB, tamamen GPU'da, ~49 t/s.
Ağırlıklar aynıdır; motor farklı olduğu için greedy yanıtlar kelime kelime aynı olmayabilir, içerik aynıdır.

    python scripts/ollama_metin_modeli.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

KAYNAK = "hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"
HEDEF = "gemma4-e4b-metin"


def main():
    mf = subprocess.run(["ollama", "show", "--modelfile", KAYNAK], capture_output=True, text=True,
                        encoding="utf-8", check=True).stdout
    satirlar = [l for l in mf.splitlines() if not l.startswith("#")]
    froms = [i for i, l in enumerate(satirlar) if l.startswith("FROM ")]
    if len(froms) != 2:
        sys.exit(f"Beklenen 2 FROM satırı (model + projektör), bulunan: {len(froms)}. Önce `ollama pull {KAYNAK}`.")
    # ilk FROM model ağırlıkları, ikincisi projektör (mmproj); projektörü çıkar
    del satirlar[froms[1]]
    with tempfile.NamedTemporaryFile("w", suffix=".Modelfile", delete=False, encoding="utf-8") as f:
        f.write("\n".join(satirlar) + "\n")
    subprocess.run(["ollama", "create", HEDEF, "-f", f.name], check=True)
    Path(f.name).unlink()
    print(subprocess.run(["ollama", "show", HEDEF], capture_output=True, text=True, encoding="utf-8").stdout)


if __name__ == "__main__":
    main()
