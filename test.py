import duckdb
con = duckdb.connect("appels_offres.duckdb")
# Vide les tables concernées
con.execute("DELETE FROM opco_mobilites WHERE description LIKE '%<div%'")
con.execute("DELETE FROM achatpublic WHERE description LIKE '%<div%'")
con.close()