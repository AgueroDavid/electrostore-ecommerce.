import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.db.session import engine
from sqlalchemy import text

def migrar():
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE ordenes ADD COLUMN estado VARCHAR(50) DEFAULT 'pendiente';"))
            conn.commit()
            print("✅ Columna 'estado' agregada correctamente a la tabla 'ordenes'")
        except Exception as e:
            print(f"❌ Error al ejecutar migración: {e}")
            print("   (Puede que la columna ya exista)")
            conn.rollback()

if __name__ == "__main__":
    migrar()