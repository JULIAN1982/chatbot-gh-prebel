/* =========================================================================
   Métricas del chatbot Preb-IA (Gestión Humana · Prebel)
   Crea la base ChatbotGH, la tabla de métricas y las vistas de indicadores.

   Se puede ejecutar varias veces: no borra datos.
   Ejecutar desde PowerShell (autenticación de Windows):
       sqlcmd -S localhost -E -i scripts\create_metrics_table.sql
   ========================================================================= */

IF DB_ID(N'ChatbotGH') IS NULL
    CREATE DATABASE ChatbotGH;
GO

USE ChatbotGH;
GO

/* --- Tabla: una fila por interacción ----------------------------------- */
IF OBJECT_ID(N'dbo.metricas_interacciones', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.metricas_interacciones (
        id                    BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_metricas PRIMARY KEY,

        -- Campos obligatorios (definidos por Gestión Humana)
        [timestamp]           DATETIME2(0)   NOT NULL,  -- Hora de Colombia
        telefono_id           CHAR(64)       NULL,      -- Huella anónima (HMAC-SHA256), nunca el teléfono
        es_recurrente         BIT            NULL,      -- Primer contacto en un día anterior
        categoria_consulta    VARCHAR(40)    NOT NULL,
        tema_especifico       NVARCHAR(120)  NOT NULL CONSTRAINT DF_metricas_tema DEFAULT N'',
        ruta_tomada           VARCHAR(30)    NOT NULL,
        requirio_escalamiento BIT            NOT NULL,
        motivo_o_brecha       NVARCHAR(500)  NOT NULL CONSTRAINT DF_metricas_motivo DEFAULT N'',

        -- Campos adicionales
        canal                 VARCHAR(20)    NOT NULL,
        tipo_personal         VARCHAR(30)    NULL,
        sede                  VARCHAR(30)    NULL,
        pregunta_enmascarada  NVARCHAR(4000) NOT NULL,  -- Cédulas y teléfonos ocultos
        tiempo_respuesta_ms   INT            NULL,
        modelo                VARCHAR(100)   NULL,
        error                 NVARCHAR(2000) NULL,      -- Lleno = falla técnica (se excluye de brechas)
        atendido_por          VARCHAR(10)    NOT NULL,  -- router (sin modelo) o model
        tokens_entrada        INT            NULL,
        tokens_salida         INT            NULL,
        tokens_cache          INT            NULL,
        costo_usd             DECIMAL(12,6)  NULL,
        registrado_en         DATETIME2(0)   NOT NULL CONSTRAINT DF_metricas_registrado DEFAULT SYSDATETIME(),

        CONSTRAINT CK_metricas_categoria CHECK (categoria_consulta IN (
            'vinculacion_y_nomina', 'creditos_y_condiciones', 'auxilios_y_beneficios', 'glosario_bp',
            'intranet_datos_sensibles', 'escalamiento_gh', 'fuera_de_alcance', 'menu_saludo')),
        CONSTRAINT CK_metricas_ruta CHECK (ruta_tomada IN (
            'autoservicio_kb', 'redirigido_intranet', 'escalado_gh', 'no_disponible', 'menu')),
        CONSTRAINT CK_metricas_canal CHECK (canal IN ('whatsapp', 'web', 'whatsapp_twilio')),
        CONSTRAINT CK_metricas_tipo CHECK (tipo_personal IS NULL OR tipo_personal IN (
            'operativo', 'impulso_y_mercado', 'administrativo', 'practicante')),
        CONSTRAINT CK_metricas_sede CHECK (sede IS NULL OR sede IN (
            'productora', 'comercial', 'rionegro', 'fuera_de_sede')),
        CONSTRAINT CK_metricas_atendido CHECK (atendido_por IN ('router', 'model'))
    );

    CREATE INDEX IX_metricas_fecha ON dbo.metricas_interacciones ([timestamp]);
    CREATE INDEX IX_metricas_usuario ON dbo.metricas_interacciones (telefono_id);
END
GO

/* --- Canal whatsapp_twilio (agregado el 28/11/2026) -----------------------
   En bases creadas antes, la restricción de canal solo aceptaba whatsapp y
   web. Se reemplaza para aceptar también whatsapp_twilio (Twilio Sandbox). */
IF NOT EXISTS (
    SELECT 1 FROM sys.check_constraints
    WHERE name = N'CK_metricas_canal' AND definition LIKE N'%whatsapp_twilio%'
)
BEGIN
    IF OBJECT_ID(N'dbo.CK_metricas_canal', N'C') IS NOT NULL
        ALTER TABLE dbo.metricas_interacciones DROP CONSTRAINT CK_metricas_canal;
    ALTER TABLE dbo.metricas_interacciones
        ADD CONSTRAINT CK_metricas_canal CHECK (canal IN ('whatsapp', 'web', 'whatsapp_twilio'));
    PRINT N'Canal whatsapp_twilio habilitado en las métricas.';
END
GO

/* --- Vistas de indicadores ----------------------------------------------
   Para verlas ordenadas, por ejemplo:
       SELECT * FROM dbo.vw_top_temas ORDER BY total DESC;
   "Consultas" = todas las interacciones excepto el menú (saludos, accesos
   rápidos y preguntas de perfil).
   ------------------------------------------------------------------------ */

-- 1. Consultas por día y categoría
CREATE OR ALTER VIEW dbo.vw_consultas_por_dia_categoria AS
SELECT
    CAST([timestamp] AS DATE) AS fecha,
    categoria_consulta,
    COUNT(*)                                        AS total,
    SUM(CASE WHEN canal IN ('whatsapp', 'whatsapp_twilio') THEN 1 ELSE 0 END) AS whatsapp,  -- Meta + Twilio
    SUM(CASE WHEN canal = 'web' THEN 1 ELSE 0 END)      AS web
FROM dbo.metricas_interacciones
GROUP BY CAST([timestamp] AS DATE), categoria_consulta;
GO

-- 2. % autoservicio vs. escalamiento, por día
--    Autoservicio = respondido con los documentos o enviado a la intranet.
CREATE OR ALTER VIEW dbo.vw_autoservicio_vs_escalamiento AS
SELECT
    fecha,
    consultas,
    autoservicio,
    escalamiento,
    no_disponible,
    errores_tecnicos,
    CAST(100.0 * autoservicio / NULLIF(consultas, 0) AS DECIMAL(5,1)) AS pct_autoservicio,
    CAST(100.0 * escalamiento / NULLIF(consultas, 0) AS DECIMAL(5,1)) AS pct_escalamiento,
    CAST(100.0 * no_disponible / NULLIF(consultas, 0) AS DECIMAL(5,1)) AS pct_no_disponible
FROM (
    SELECT
        CAST([timestamp] AS DATE) AS fecha,
        COUNT(*) AS consultas,
        SUM(CASE WHEN ruta_tomada IN ('autoservicio_kb', 'redirigido_intranet') THEN 1 ELSE 0 END) AS autoservicio,
        SUM(CASE WHEN ruta_tomada = 'escalado_gh' THEN 1 ELSE 0 END) AS escalamiento,
        SUM(CASE WHEN ruta_tomada = 'no_disponible' AND error IS NULL THEN 1 ELSE 0 END) AS no_disponible,
        SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END) AS errores_tecnicos
    FROM dbo.metricas_interacciones
    WHERE ruta_tomada <> 'menu'
    GROUP BY CAST([timestamp] AS DATE)
) AS d;
GO

-- 3. Top temas (sin menú ni errores técnicos)
CREATE OR ALTER VIEW dbo.vw_top_temas AS
SELECT
    tema_especifico,
    categoria_consulta,
    COUNT(*)         AS total,
    MAX([timestamp]) AS ultima_vez
FROM dbo.metricas_interacciones
WHERE ruta_tomada <> 'menu' AND error IS NULL AND tema_especifico <> N''
GROUP BY tema_especifico, categoria_consulta;
GO

-- 4. Top brechas: vacíos, ambigüedades o contradicciones que reportó el modelo.
--    Excluye fallas técnicas (error lleno) y los motivos fijos del enrutador.
CREATE OR ALTER VIEW dbo.vw_top_brechas AS
SELECT
    motivo_o_brecha,
    categoria_consulta,
    ruta_tomada,
    COUNT(*)         AS total,
    MAX([timestamp]) AS ultima_vez
FROM dbo.metricas_interacciones
WHERE error IS NULL AND atendido_por = 'model' AND motivo_o_brecha <> N''
GROUP BY motivo_o_brecha, categoria_consulta, ruta_tomada;
GO

-- 5. Usuarios únicos y recurrentes, por día
CREATE OR ALTER VIEW dbo.vw_usuarios_recurrentes AS
SELECT
    fecha,
    usuarios_unicos,
    usuarios_recurrentes,
    CAST(100.0 * usuarios_recurrentes / NULLIF(usuarios_unicos, 0) AS DECIMAL(5,1)) AS pct_recurrentes
FROM (
    SELECT
        CAST([timestamp] AS DATE) AS fecha,
        COUNT(DISTINCT telefono_id) AS usuarios_unicos,
        COUNT(DISTINCT CASE WHEN es_recurrente = 1 THEN telefono_id END) AS usuarios_recurrentes
    FROM dbo.metricas_interacciones
    WHERE telefono_id IS NOT NULL
    GROUP BY CAST([timestamp] AS DATE)
) AS d;
GO

-- 6. Uso del modelo por día: costo y tiempos (para la presentación)
CREATE OR ALTER VIEW dbo.vw_uso_modelo_por_dia AS
SELECT
    CAST([timestamp] AS DATE)                    AS fecha,
    COUNT(*)                                     AS interacciones,
    SUM(CASE WHEN atendido_por = 'model' THEN 1 ELSE 0 END)  AS respondidas_por_modelo,
    SUM(CASE WHEN atendido_por = 'router' THEN 1 ELSE 0 END) AS resueltas_sin_modelo,
    CAST(SUM(ISNULL(costo_usd, 0)) AS DECIMAL(10,4)) AS costo_total_usd,
    AVG(CASE WHEN atendido_por = 'model' THEN tiempo_respuesta_ms END) AS tiempo_prom_modelo_ms
FROM dbo.metricas_interacciones
GROUP BY CAST([timestamp] AS DATE);
GO

PRINT N'Listo: base ChatbotGH, tabla dbo.metricas_interacciones y 6 vistas.';
GO
