-- Esquema de entidad.sqlite3
-- Solo estructura, sin registros. Exportado el 2026-11-30.
PRAGMA foreign_keys=ON;

CREATE TABLE "dgii_mock_administradorentidad" ("clave" varchar(20) NOT NULL PRIMARY KEY, "usuario" varchar(150) NOT NULL UNIQUE, "password" varchar(256) NOT NULL);

CREATE TABLE "dgii_mock_auditoriaentidad" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "fecha" datetime NOT NULL, "actor" varchar(150) NOT NULL, "accion" varchar(100) NOT NULL, "detalle" text NOT NULL, "recepcion_id" char(32) NULL REFERENCES "dgii_mock_recepcionlocal" ("track_id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "dgii_mock_configuracionentidad" ("clave" varchar(20) NOT NULL PRIMARY KEY, "automatico" bool NOT NULL, "escenario" varchar(30) NOT NULL, "demora_segundos" integer unsigned NOT NULL CHECK ("demora_segundos" >= 0), "rnc_autorizado" varchar(11) NOT NULL, "semilla_cargada" bool NOT NULL);

CREATE TABLE "dgii_mock_contribuyentelocal" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "identificacion" varchar(11) NOT NULL UNIQUE, "nombre" varchar(150) NOT NULL, "activo" bool NOT NULL, "emisor" bool NOT NULL, "receptor_credito" bool NOT NULL);

CREATE TABLE "dgii_mock_intentoaccesoentidad" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "ip" varchar(45) NOT NULL, "fecha" datetime NOT NULL);

CREATE TABLE "dgii_mock_rangolocal" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "tipo" varchar(2) NOT NULL, "desde" bigint unsigned NOT NULL CHECK ("desde" >= 0), "hasta" bigint unsigned NOT NULL CHECK ("hasta" >= 0), "vencimiento" date NOT NULL, "activo" bool NOT NULL, "emisor_id" bigint NOT NULL REFERENCES "dgii_mock_contribuyentelocal" ("id") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "rango_local_valido" CHECK (("desde" >= 1 AND "hasta" >= ("desde"))));

CREATE TABLE "dgii_mock_recepcionlocal" ("track_id" char(32) NOT NULL PRIMARY KEY, "emisor" varchar(11) NOT NULL, "encf" varchar(13) NOT NULL, "tipo" varchar(2) NOT NULL, "xml" text NOT NULL, "sha256" varchar(64) NOT NULL, "estado" varchar(30) NOT NULL, "recibida" datetime NOT NULL, "procesar_desde" datetime NOT NULL, "procesada" datetime NULL, "comprobaciones" text NOT NULL CHECK ((JSON_VALID("comprobaciones") OR "comprobaciones" IS NULL)), CONSTRAINT "recepcion_local_unica" UNIQUE ("emisor", "encf"));

CREATE TABLE "django_migrations" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app" varchar(255) NOT NULL, "name" varchar(255) NOT NULL, "applied" datetime NOT NULL);

CREATE INDEX "dgii_mock_auditoriaentidad_recepcion_id_fabd5dc4" ON "dgii_mock_auditoriaentidad" ("recepcion_id");

CREATE INDEX "dgii_mock_intentoaccesoentidad_ip_78e608fe" ON "dgii_mock_intentoaccesoentidad" ("ip");

CREATE INDEX "dgii_mock_rangolocal_emisor_id_18b77349" ON "dgii_mock_rangolocal" ("emisor_id");

CREATE INDEX "dgii_mock_recepcionlocal_estado_52097864" ON "dgii_mock_recepcionlocal" ("estado");
