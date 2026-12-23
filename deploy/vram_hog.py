import os, time, torch
gib = float(os.environ.get("HOG_GIB", "5.5"))
torch.cuda.init()
n = int(gib * (1024 ** 3) // 4)
t = torch.empty(n, dtype=torch.float32, device="cuda:0")
t.fill_(1.0)
print(f"vram-hog reserved {gib} GiB", flush=True)
while True:
    time.sleep(60)
