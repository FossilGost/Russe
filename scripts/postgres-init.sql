\getenv app_password SLOVO_POSTGRES_PASSWORD
CREATE ROLE slovo LOGIN PASSWORD :'app_password';
ALTER DATABASE slovo OWNER TO slovo;
