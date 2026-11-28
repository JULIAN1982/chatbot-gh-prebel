/* =========================================================================
   Historial de conversación de Preb-IA en SQL Server (HISTORY_BACKEND=sqlserver).

   Crea, en la base ChatbotGH:
   - el esquema "historial", separado de las métricas (dbo), con las tablas
     usuarios, mensajes y mensajes_procesados;
   - permisos para chatbot_metricas (el usuario de la app): leer, escribir y
     borrar SOLO en el esquema historial. En las métricas sigue solo con INSERT;
   - el rol lectura_indicadores para Gestión Humana: puede leer las vistas de
     métricas y tiene DENEGADO el esquema historial (las conversaciones).

   Se puede ejecutar varias veces: no borra datos.
   Requiere haber creado antes la base (create_metrics_table.sql). Si ya existe
   el usuario chatbot_metricas (create_sql_login.sql), le da los permisos.

   Ejecutar desde PowerShell (con tu usuario de Windows):
       sqlcmd -S localhost -E -f 65001 -i scripts\create_history_tables.sql
   ========================================================================= */

USE ChatbotGH;
GO

IF SCHEMA_ID(N'historial') IS NULL
    EXEC(N'CREATE SCHEMA historial');
GO

-- <tablas> (las pruebas automáticas reutilizan este bloque en otro esquema)
IF OBJECT_ID(N'historial.usuarios', N'U') IS NULL
CREATE TABLE historial.usuarios (
    huella                   VARCHAR(64)    NOT NULL CONSTRAINT PK_historial_usuarios PRIMARY KEY,
    tipo_personal            VARCHAR(30)    NULL,
    sede                     VARCHAR(30)    NULL,
    primer_contacto          DATETIME2(0)   NOT NULL,  -- Hora de Colombia
    ultimo_contacto          DATETIME2(0)   NOT NULL,  -- Hora de Colombia (borrado a los 30 días sin uso)
    pregunta_abierta         VARCHAR(30)    NULL,      -- staff_type | site | delete_confirm
    texto_pendiente          NVARCHAR(4000) NULL,
    tipo_personal_preguntado BIT            NOT NULL CONSTRAINT DF_historial_preguntado DEFAULT 0
);

IF OBJECT_ID(N'historial.mensajes', N'U') IS NULL
CREATE TABLE historial.mensajes (
    id         BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_historial_mensajes PRIMARY KEY,
    huella     VARCHAR(64)   NOT NULL
               CONSTRAINT FK_historial_mensajes_usuarios REFERENCES historial.usuarios(huella) ON DELETE CASCADE,
    rol        VARCHAR(10)   NOT NULL CONSTRAINT CK_historial_rol CHECK (rol IN ('user', 'assistant')),
    contenido  NVARCHAR(MAX) NOT NULL,
    creado_en  DATETIME2(0)  NOT NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes
               WHERE name = N'IX_historial_mensajes_huella' AND object_id = OBJECT_ID(N'historial.mensajes'))
    CREATE INDEX IX_historial_mensajes_huella ON historial.mensajes (huella, id);

IF OBJECT_ID(N'historial.mensajes_procesados', N'U') IS NULL
CREATE TABLE historial.mensajes_procesados (
    id_mensaje   VARCHAR(200) NOT NULL CONSTRAINT PK_historial_procesados PRIMARY KEY,  -- ID de WhatsApp
    procesado_en DATETIME2(0) NOT NULL
);
-- </tablas>
GO

/* --- Permisos de la app (chatbot_metricas) ------------------------------- */
IF DATABASE_PRINCIPAL_ID(N'chatbot_metricas') IS NOT NULL
BEGIN
    GRANT SELECT, INSERT, UPDATE, DELETE ON SCHEMA::historial TO chatbot_metricas;
    PRINT N'Permisos del historial dados a chatbot_metricas (métricas: siguen solo con INSERT).';
END
ELSE
    PRINT N'Aviso: no existe el usuario chatbot_metricas. Si usas Docker, ejecuta create_sql_login.sql y luego este script otra vez.';
GO

/* --- Rol para Gestión Humana: indicadores sí, conversaciones no ----------
   Para darle acceso a una persona de Gestión Humana (ya creada como usuario):
       ALTER ROLE lectura_indicadores ADD MEMBER [nombre_del_usuario];
   Nota: un DENY no aplica a administradores (db_owner / sysadmin). El usuario
   de Gestión Humana NO debe ser administrador de la base.
   ------------------------------------------------------------------------ */
IF DATABASE_PRINCIPAL_ID(N'lectura_indicadores') IS NULL
    CREATE ROLE lectura_indicadores;
GO

GRANT SELECT ON dbo.vw_consultas_por_dia_categoria  TO lectura_indicadores;
GRANT SELECT ON dbo.vw_autoservicio_vs_escalamiento TO lectura_indicadores;
GRANT SELECT ON dbo.vw_top_temas                    TO lectura_indicadores;
GRANT SELECT ON dbo.vw_top_brechas                  TO lectura_indicadores;
GRANT SELECT ON dbo.vw_usuarios_recurrentes         TO lectura_indicadores;
GRANT SELECT ON dbo.vw_uso_modelo_por_dia           TO lectura_indicadores;
DENY SELECT, INSERT, UPDATE, DELETE ON SCHEMA::historial TO lectura_indicadores;
GO

PRINT N'Listo: esquema historial (usuarios, mensajes, mensajes_procesados) y rol lectura_indicadores.';
GO
