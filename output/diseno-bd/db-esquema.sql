-- Esquema de db.sqlite3
-- Solo estructura, sin registros. Exportado el 2026-11-30.
PRAGMA foreign_keys=ON;

CREATE TABLE "auth_group" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(150) NOT NULL UNIQUE);

CREATE TABLE "auth_group_permissions" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "group_id" integer NOT NULL REFERENCES "auth_group" ("id") DEFERRABLE INITIALLY DEFERRED, "permission_id" integer NOT NULL REFERENCES "auth_permission" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "auth_permission" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "content_type_id" integer NOT NULL REFERENCES "django_content_type" ("id") DEFERRABLE INITIALLY DEFERRED, "codename" varchar(100) NOT NULL, "name" varchar(255) NOT NULL);

CREATE TABLE "comprobantes_comprobante" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "tipo_ecf" varchar(2) NOT NULL, "e_ncf" varchar(19) NULL UNIQUE, "estado" varchar(15) NOT NULL, "fecha_emision" datetime NOT NULL, "monto_gravado" decimal NOT NULL, "monto_exento" decimal NOT NULL, "itbis" decimal NOT NULL, "monto_total" decimal NOT NULL, "xml_content" text NOT NULL, "pdf_path" varchar(255) NOT NULL, "motivo_rechazo" varchar(255) NOT NULL, "emisor_id" bigint NOT NULL REFERENCES "emisores_emisor" ("id") DEFERRABLE INITIALLY DEFERRED, "receptor_id" bigint NOT NULL REFERENCES "comprobantes_receptor" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "comprobantes_itemcomprobante" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "numero_linea" integer unsigned NOT NULL CHECK ("numero_linea" >= 0), "nombre_item" varchar(200) NOT NULL, "cantidad" decimal NOT NULL, "precio_unitario" decimal NOT NULL, "monto_item" decimal NOT NULL, "comprobante_id" bigint NOT NULL REFERENCES "comprobantes_comprobante" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "comprobantes_receptor" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "rnc_cedula" varchar(11) NOT NULL, "nombre" varchar(200) NOT NULL, "email" varchar(254) NOT NULL);

CREATE TABLE "dgii_mock_colacontingencia" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "intentos" integer unsigned NOT NULL CHECK ("intentos" >= 0), "proximo_intento" datetime NOT NULL, "comprobante_id" bigint NOT NULL UNIQUE REFERENCES "comprobantes_comprobante" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "dgii_mock_logtransaccion" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "evento" varchar(50) NOT NULL, "detalle" text NOT NULL, "timestamp" datetime NOT NULL, "comprobante_id" bigint NOT NULL REFERENCES "comprobantes_comprobante" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "django_admin_log" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "object_id" text NULL, "object_repr" varchar(200) NOT NULL, "action_flag" smallint unsigned NOT NULL CHECK ("action_flag" >= 0), "change_message" text NOT NULL, "content_type_id" integer NULL REFERENCES "django_content_type" ("id") DEFERRABLE INITIALLY DEFERRED, "user_id" bigint NOT NULL REFERENCES "usuarios_usuario" ("id") DEFERRABLE INITIALLY DEFERRED, "action_time" datetime NOT NULL);

CREATE TABLE "django_content_type" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app_label" varchar(100) NOT NULL, "model" varchar(100) NOT NULL);

CREATE TABLE "django_migrations" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app" varchar(255) NOT NULL, "name" varchar(255) NOT NULL, "applied" datetime NOT NULL);

CREATE TABLE "django_session" ("session_key" varchar(40) NOT NULL PRIMARY KEY, "session_data" text NOT NULL, "expire_date" datetime NOT NULL);

CREATE TABLE "emisores_certificado" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "ruta_archivo" varchar(255) NOT NULL, "fecha_expiracion" date NOT NULL, "activo" bool NOT NULL, "emisor_id" bigint NOT NULL REFERENCES "emisores_emisor" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "emisores_emisor" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "rnc" varchar(11) NOT NULL UNIQUE, "razon_social" varchar(200) NOT NULL, "direccion" varchar(255) NOT NULL, "usuario_id" bigint NOT NULL UNIQUE REFERENCES "usuarios_usuario" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "frontend_data_borradorregistro" ("id" char(32) NOT NULL PRIMARY KEY, "tipo_ecf" varchar(2) NOT NULL, "fecha_creacion" datetime NULL, "fecha_emision" date NULL, "tipo_ingreso" varchar(2) NOT NULL, "tipo_pago" varchar(10) NOT NULL, "termino_pago" varchar(30) NOT NULL, "fecha_vencimiento" date NULL, "forma_pago" varchar(2) NOT NULL, "lineas" text NOT NULL CHECK ((JSON_VALID("lineas") OR "lineas" IS NULL)), "revision_lineas" integer unsigned NOT NULL CHECK ("revision_lineas" >= 0), "totales_guardados" text NULL CHECK ((JSON_VALID("totales_guardados") OR "totales_guardados" IS NULL)), "huella_totales" varchar(64) NOT NULL, "fecha_guardado" datetime NULL, "cliente_id" bigint NULL REFERENCES "frontend_data_clienteregistro" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "frontend_data_cargainicial" ("clave" varchar(50) NOT NULL PRIMARY KEY, "fecha" datetime NOT NULL);

CREATE TABLE "frontend_data_clienteregistro" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "nombre" varchar(200) NOT NULL, "identificacion" varchar(11) NOT NULL UNIQUE, "tipo_identificacion" varchar(10) NOT NULL, "telefono" varchar(30) NOT NULL, "direccion" varchar(500) NOT NULL, "email" varchar(254) NOT NULL, "activo" bool NOT NULL, "fecha_registro" datetime NULL, "fecha_modificacion" datetime NULL);

CREATE TABLE "frontend_data_configuracionemisor" ("clave" varchar(30) NOT NULL PRIMARY KEY, "datos" text NOT NULL CHECK ((JSON_VALID("datos") OR "datos" IS NULL)));

CREATE TABLE "frontend_data_eventooperacion" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "fecha" datetime NOT NULL, "evento" varchar(50) NOT NULL, "detalle" text NOT NULL, "operacion_id" char(32) NOT NULL REFERENCES "frontend_data_operacionemision" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "frontend_data_eventoregistro" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "timestamp" datetime NOT NULL, "usuario" varchar(150) NOT NULL, "tipo_usuario" varchar(100) NOT NULL, "modulo" varchar(30) NOT NULL, "modulo_display" varchar(100) NOT NULL, "titulo" varchar(250) NOT NULL, "descripcion" text NOT NULL, "referencia_tipo" varchar(30) NOT NULL, "referencia_id" bigint unsigned NULL CHECK ("referencia_id" >= 0), "referencia_codigo" varchar(100) NOT NULL, "resultado" varchar(30) NOT NULL, "resultado_display" varchar(100) NOT NULL, "codigo_error" varchar(100) NOT NULL, "ip" varchar(45) NOT NULL, "hash_seguridad" varchar(200) NOT NULL, "detalles_tecnicos" text NOT NULL CHECK ((JSON_VALID("detalles_tecnicos") OR "detalles_tecnicos" IS NULL)));

CREATE TABLE "frontend_data_facturaregistro" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "e_ncf" varchar(19) NOT NULL UNIQUE, "tipo_ecf" varchar(2) NOT NULL, "fecha_emision" datetime NOT NULL, "monto_total" decimal NOT NULL, "estado" varchar(15) NOT NULL, "track_id" varchar(100) NOT NULL, "total_conceptos" integer unsigned NOT NULL CHECK ("total_conceptos" >= 0), "huella_seguridad" varchar(200) NOT NULL, "lineas" text NOT NULL CHECK ((JSON_VALID("lineas") OR "lineas" IS NULL)), "tipo_ingreso" varchar(2) NOT NULL, "tipo_pago" varchar(10) NOT NULL, "forma_pago" varchar(2) NOT NULL, "fecha_vencimiento" date NULL, "vencimiento_secuencia" varchar(20) NOT NULL, "causal_anulacion" text NOT NULL, "acta_anulacion" varchar(100) NOT NULL, "fecha_anulacion" varchar(50) NOT NULL, "borrador_id" char(32) NULL UNIQUE REFERENCES "frontend_data_borradorregistro" ("id") DEFERRABLE INITIALLY DEFERRED, "cliente_id" bigint NOT NULL REFERENCES "frontend_data_clienteregistro" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "frontend_data_operacionemision" ("id" char(32) NOT NULL PRIMARY KEY, "numero" bigint unsigned NOT NULL CHECK ("numero" >= 0), "e_ncf" varchar(19) NOT NULL UNIQUE, "estado" varchar(20) NOT NULL, "creada" datetime NOT NULL, "actualizada" datetime NOT NULL, "instantanea" text NOT NULL CHECK ((JSON_VALID("instantanea") OR "instantanea" IS NULL)), "xml" text NOT NULL, "xml_sha256" varchar(64) NOT NULL, "intentos" integer unsigned NOT NULL CHECK ("intentos" >= 0), "proximo_intento" datetime NULL, "bloqueo_token" char(32) NULL, "bloqueo_hasta" datetime NULL, "envio_iniciado" datetime NULL, "ultimo_error" text NOT NULL, "borrador_id" char(32) NOT NULL UNIQUE REFERENCES "frontend_data_borradorregistro" ("id") DEFERRABLE INITIALLY DEFERRED, "factura_id" bigint NOT NULL UNIQUE REFERENCES "frontend_data_facturaregistro" ("id") DEFERRABLE INITIALLY DEFERRED, "secuencia_id" varchar(2) NOT NULL REFERENCES "frontend_data_secuencialocal" ("tipo_ecf") DEFERRABLE INITIALLY DEFERRED, "resultado_entidad" text NOT NULL CHECK ((JSON_VALID("resultado_entidad") OR "resultado_entidad" IS NULL)), "firma" text NOT NULL CHECK ((JSON_VALID("firma") OR "firma" IS NULL)), CONSTRAINT "reserva_unica_por_tipo" UNIQUE ("secuencia_id", "numero"));

CREATE TABLE "frontend_data_secuencialocal" ("tipo_ecf" varchar(2) NOT NULL PRIMARY KEY, "siguiente" bigint unsigned NOT NULL CHECK ("siguiente" >= 0), "limite" bigint unsigned NOT NULL CHECK ("limite" >= 0), "activa" bool NOT NULL, "vencimiento" date NULL, CONSTRAINT "secuencia_positiva" CHECK ("siguiente" >= 1));

CREATE TABLE "usuarios_intentoacceso" ("clave" varchar(64) NOT NULL PRIMARY KEY, "fallos" integer unsigned NOT NULL CHECK ("fallos" >= 0), "inicio" datetime NOT NULL);

CREATE TABLE "usuarios_usuario" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "password" varchar(128) NOT NULL, "last_login" datetime NULL, "is_superuser" bool NOT NULL, "username" varchar(150) NOT NULL UNIQUE, "first_name" varchar(150) NOT NULL, "last_name" varchar(150) NOT NULL, "email" varchar(254) NOT NULL, "is_staff" bool NOT NULL, "is_active" bool NOT NULL, "date_joined" datetime NOT NULL, "rol" varchar(10) NOT NULL, "session_version" integer unsigned NOT NULL CHECK ("session_version" >= 0));

CREATE TABLE "usuarios_usuario_groups" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "usuario_id" bigint NOT NULL REFERENCES "usuarios_usuario" ("id") DEFERRABLE INITIALLY DEFERRED, "group_id" integer NOT NULL REFERENCES "auth_group" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "usuarios_usuario_user_permissions" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "usuario_id" bigint NOT NULL REFERENCES "usuarios_usuario" ("id") DEFERRABLE INITIALLY DEFERRED, "permission_id" integer NOT NULL REFERENCES "auth_permission" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE INDEX "auth_group_permissions_group_id_b120cbf9" ON "auth_group_permissions" ("group_id");

CREATE UNIQUE INDEX "auth_group_permissions_group_id_permission_id_0cd325b0_uniq" ON "auth_group_permissions" ("group_id", "permission_id");

CREATE INDEX "auth_group_permissions_permission_id_84c5c92e" ON "auth_group_permissions" ("permission_id");

CREATE INDEX "auth_permission_content_type_id_2f476e4b" ON "auth_permission" ("content_type_id");

CREATE UNIQUE INDEX "auth_permission_content_type_id_codename_01ab375a_uniq" ON "auth_permission" ("content_type_id", "codename");

CREATE INDEX "comprobantes_comprobante_emisor_id_c3a85375" ON "comprobantes_comprobante" ("emisor_id");

CREATE INDEX "comprobantes_comprobante_receptor_id_e8e9c992" ON "comprobantes_comprobante" ("receptor_id");

CREATE INDEX "comprobantes_itemcomprobante_comprobante_id_edd40358" ON "comprobantes_itemcomprobante" ("comprobante_id");

CREATE INDEX "dgii_mock_logtransaccion_comprobante_id_2a6088ef" ON "dgii_mock_logtransaccion" ("comprobante_id");

CREATE INDEX "django_admin_log_content_type_id_c4bce8eb" ON "django_admin_log" ("content_type_id");

CREATE INDEX "django_admin_log_user_id_c564eba6" ON "django_admin_log" ("user_id");

CREATE UNIQUE INDEX "django_content_type_app_label_model_76bd3d3b_uniq" ON "django_content_type" ("app_label", "model");

CREATE INDEX "django_session_expire_date_a5c62663" ON "django_session" ("expire_date");

CREATE INDEX "emisores_certificado_emisor_id_fb0d148b" ON "emisores_certificado" ("emisor_id");

CREATE INDEX "frontend_data_borradorregistro_cliente_id_82997878" ON "frontend_data_borradorregistro" ("cliente_id");

CREATE INDEX "frontend_data_clienteregistro_activo_a210e5b2" ON "frontend_data_clienteregistro" ("activo");

CREATE INDEX "frontend_data_eventooperacion_operacion_id_8815e236" ON "frontend_data_eventooperacion" ("operacion_id");

CREATE INDEX "frontend_data_eventoregistro_modulo_0af7b8f9" ON "frontend_data_eventoregistro" ("modulo");

CREATE INDEX "frontend_data_eventoregistro_resultado_44754bc9" ON "frontend_data_eventoregistro" ("resultado");

CREATE INDEX "frontend_data_eventoregistro_timestamp_293528e4" ON "frontend_data_eventoregistro" ("timestamp");

CREATE INDEX "frontend_data_facturaregistro_cliente_id_541cbace" ON "frontend_data_facturaregistro" ("cliente_id");

CREATE INDEX "frontend_data_facturaregistro_estado_0383f5f7" ON "frontend_data_facturaregistro" ("estado");

CREATE INDEX "frontend_data_facturaregistro_fecha_emision_f32ec14b" ON "frontend_data_facturaregistro" ("fecha_emision");

CREATE INDEX "frontend_data_facturaregistro_tipo_ecf_9926a895" ON "frontend_data_facturaregistro" ("tipo_ecf");

CREATE INDEX "frontend_data_operacionemision_estado_ea9a82b2" ON "frontend_data_operacionemision" ("estado");

CREATE INDEX "frontend_data_operacionemision_proximo_intento_d59d6a35" ON "frontend_data_operacionemision" ("proximo_intento");

CREATE INDEX "frontend_data_operacionemision_secuencia_id_e1bc4153" ON "frontend_data_operacionemision" ("secuencia_id");

CREATE INDEX "usuarios_usuario_groups_group_id_e77f6dcf" ON "usuarios_usuario_groups" ("group_id");

CREATE INDEX "usuarios_usuario_groups_usuario_id_7a34077f" ON "usuarios_usuario_groups" ("usuario_id");

CREATE UNIQUE INDEX "usuarios_usuario_groups_usuario_id_group_id_4ed5b09e_uniq" ON "usuarios_usuario_groups" ("usuario_id", "group_id");

CREATE INDEX "usuarios_usuario_user_permissions_permission_id_4e5c0f2f" ON "usuarios_usuario_user_permissions" ("permission_id");

CREATE INDEX "usuarios_usuario_user_permissions_usuario_id_60aeea80" ON "usuarios_usuario_user_permissions" ("usuario_id");

CREATE UNIQUE INDEX "usuarios_usuario_user_permissions_usuario_id_permission_id_217cadcd_uniq" ON "usuarios_usuario_user_permissions" ("usuario_id", "permission_id");
