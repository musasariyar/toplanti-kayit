# Windows: çift tıkla, konsol penceresi açılmadan arayüz açılır.
import os, runpy, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayit_web.py"), run_name="__main__")
