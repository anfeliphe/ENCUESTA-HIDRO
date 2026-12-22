import base64
import csv
import io
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from app import app

class Visitas(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"CLAVE_CAMPO":"ensayo-campo-00001","CLAVE_REVISION":"ensayo-revision-00002",
                             "DATABASE_URL":"sqlite:///" + str(Path(temp.name)/"visitas.db"),"RENDER":""})
        env.start()
        self.addCleanup(env.stop)
        self.client = self.enterContext(TestClient(app))
        self.campo = {"Authorization":"Bearer ensayo-campo-00001"}
        self.revision = {"Authorization":"Bearer ensayo-revision-00002"}
        img = io.BytesIO()
        Image.new("RGB",(40,30)).save(img,"JPEG")
        self.body = dict(visita=str(uuid4()), brigada="B1", municipio="Bogotá", barrio="Centro",
            direccion="Calle 3 # 4-5", uso="Residencial", pisos=2, material="Concreto", estado="Regular",
            descripcion="Reja gris y dos entradas", agua="Sí", medidor="Sí", tanque="No", cajilla="Sí",
            lat=4.65, lng=-74.08, precision_m=9, captura=datetime.now(UTC).isoformat(),
            foto=base64.b64encode(img.getvalue()).decode())

    def post(self, **changes):
        return self.client.post("/api/visitas",json=self.body | changes,headers=self.campo)

    def test_guardado_foto_y_csv(self):
        receipt=self.post().json()
        self.assertTrue(receipt["predio"].startswith("CAM-"))
        self.assertEqual(self.post().json(),receipt)
        self.assertEqual(self.post(pisos=3).status_code,409)
        rows=self.client.get("/api/visitas",headers=self.revision).json()["visitas"]
        self.assertEqual(len(rows),1)
        self.assertNotIn("foto", rows[0]["respuestas"])
        route="/api/visitas/"+receipt["visita"]
        photo=self.client.get(route+"/foto",headers=self.revision)
        self.assertEqual(Image.open(io.BytesIO(photo.content)).size,(40,30))
        content=self.client.get(route+"/hidro.csv",headers=self.revision).content.decode("utf-8-sig")
        values=next(csv.DictReader(io.StringIO(content),delimiter=";"))
        self.assertEqual(values["id_predio_demo"],receipt["predio"])
        self.assertEqual(values["dato_simulado"],"No")
        self.assertEqual(values["numero_habitantes"],"")

    def test_calidad_y_acceso(self):
        for change in [{"precision_m":21},{"lat":91},{"captura":(datetime.now(UTC)-timedelta(minutes=16)).isoformat()},
                       {"foto":"aaaa"},{"foto":""},{"pisos":0},{"agua":"No","horas":6}]:
            self.assertEqual(self.post(**change).status_code,422,change)
        self.assertFalse(self.client.get("/api/visitas",headers=self.revision).json()["visitas"])
        route="/api/visitas/"+self.body["visita"]
        for path in ["/api/visitas",route+"/foto",route+"/hidro.csv"]:
            self.assertEqual(self.client.get(path,headers=self.campo).status_code,401)
        self.assertEqual(self.client.post("/api/visitas",json=self.body).status_code,401)
        self.assertEqual(self.client.post("/api/visitas",json=self.body,headers=self.revision).status_code,401)
        self.assertEqual(self.post(medidor="Sin información").status_code,200)
        self.assertEqual(self.client.get(route+"/hidro.csv",headers=self.revision).status_code,422)

    def test_visitas_repetidas_se_conservan(self):
        for _ in range(2):
            self.assertEqual(self.post(predio="P-001",visita=str(uuid4())).status_code,200)
        self.assertEqual(len(self.client.get("/api/visitas?predio=P-001",headers=self.revision).json()["visitas"]),2)
        self.assertFalse(self.client.get("/api/visitas?predio=P-002",headers=self.revision).json()["visitas"])

if __name__ == "__main__":
    unittest.main()
