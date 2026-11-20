import os
import osmnx as ox

# --- TAMBAHKAN BARIS INI ---
ox.settings.overpass_url = "https://overpass.kumi.systems/api/interpreter"
ox.settings.overpass_rate_limit = False # Mematikan cek limit agar tidak menunggu 60 detik
# ---------------------------

OUTPUT_PATH = "data/balikpapan_drive.graphml"

def main():
    if os.path.exists(OUTPUT_PATH):
        print(f"File sudah ada: {OUTPUT_PATH}. Hapus dulu jika ingin unduh ulang.")
        return

    print("Mengunduh graph Balikpapan dari OpenStreetMap (via mirror)...")
    try:
        # Coba unduh via place
        G = ox.graph_from_place("Balikpapan, Indonesia", network_type="drive")
    except Exception as e:
        print(f"Gagal via place: {e}. Mencoba via koordinat...")
        # Fallback ke point jika place gagal
        G = ox.graph_from_point((-1.2379, 116.8529), dist=15000, network_type="drive")

    ox.save_graphml(G, OUTPUT_PATH)
    print(f"Berhasil disimpan: {OUTPUT_PATH}")
    print(f"Nodes: {len(G.nodes)}, Edges: {len(G.edges)}")

if __name__ == "__main__":
    main()