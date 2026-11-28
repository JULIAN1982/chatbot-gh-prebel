/* =========================================================================
   Usuario SQL para que Preb-IA (en Docker) guarde métricas en ChatbotGH.

   Desde Docker no sirve la autenticación de Windows, así que la app entra
   con este usuario. Solo puede INSERTAR filas en la tabla de métricas
   (mínimo privilegio): no puede leer, cambiar ni borrar nada más.

   Ejecutar desde PowerShell (con tu usuario de Windows), cambiando la clave:
       sqlcmd -S localhost -E -f 65001 -i scripts\create_sql_login.sql -v APP_PASSWORD="TuClaveSegura2026"

   La clave: al menos 8 caracteres con mayúsculas, minúsculas y números.
   Evita comillas ( ' " ) y el signo $. Se puede ejecutar de nuevo para
   cambiar la clave.
   ========================================================================= */

USE master;
GO

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'chatbot_metricas')
    CREATE LOGIN chatbot_metricas
        WITH PASSWORD = N'$(APP_PASSWORD)', DEFAULT_DATABASE = ChatbotGH, CHECK_POLICY = ON;
ELSE
    ALTER LOGIN chatbot_metricas WITH PASSWORD = N'$(APP_PASSWORD)';
GO

USE ChatbotGH;
GO

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'chatbot_metricas')
    CREATE USER chatbot_metricas FOR LOGIN chatbot_metricas;
GO

GRANT INSERT ON dbo.metricas_interacciones TO chatbot_metricas;
GO

PRINT N'Listo: usuario chatbot_metricas con permiso para insertar métricas en ChatbotGH.';
GO
