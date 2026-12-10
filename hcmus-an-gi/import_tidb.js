// Import hcmus_an_gi_full.sql vao TiDB Cloud (thay cho mysql.exe cua XAMPP bi loi TLS)
// Cach chay:  npm i mysql2   (neu chua co)   ->   node import_tidb.js
const fs = require('fs');
const path = require('path');
const readline = require('readline');
const mysql = require('mysql2/promise');

const CFG = {
  host: 'gateway01.ap-southeast-1.prod.aws.tidbcloud.com',
  port: 4000,
  user: '3FzH7n2LqeSmnsi.root',
  database: 'hcmus_an_gi',
};
const SQL_FILE = path.join(__dirname, 'hcmus_an_gi_full.sql');

function askHidden(question) {
  return new Promise((resolve) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl._writeToOutput = (s) => { if (!rl._muted) rl.output.write(s); };
    rl.question(question, (ans) => { rl.close(); process.stdout.write('\n'); resolve(ans); });
    rl._muted = true;
  });
}

function splitStatements(sql) {
  // Bo dong comment "--", tach theo dau ; o cuoi dong
  const noComments = sql.split(/\r?\n/).filter((l) => !l.trim().startsWith('--')).join('\n');
  return noComments
    .split(/;\s*\n/)
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
}

(async () => {
  if (!fs.existsSync(SQL_FILE)) {
    console.error('[LOI] Khong thay', SQL_FILE, '- dat file .sql cung thu muc voi script.');
    process.exit(1);
  }
  const password = await askHidden('Nhap password TiDB: ');
  const ssl = { minVersion: 'TLSv1.2', rejectUnauthorized: true };

  // 1. Tao DB neu chua co
  console.log('[1/3] Ket noi & tao database neu chua co...');
  const root = await mysql.createConnection({ host: CFG.host, port: CFG.port, user: CFG.user, password, ssl });
  await root.query(`CREATE DATABASE IF NOT EXISTS \`${CFG.database}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci`);
  await root.end();

  const conn = await mysql.createConnection({ ...CFG, password, ssl, charset: 'utf8mb4', dateStrings: true });

  // 2. Backup du lieu hien tai ra JSON
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
  const backupFile = path.join(__dirname, `backup_tidb_${stamp}.json`);
  console.log('[2/3] Backup du lieu hien tai ->', path.basename(backupFile));
  const backup = {};
  const [tables] = await conn.query('SHOW TABLES');
  for (const row of tables) {
    const t = Object.values(row)[0];
    const [[ddl]] = await conn.query(`SHOW CREATE TABLE \`${t}\``);
    const [rows] = await conn.query(`SELECT * FROM \`${t}\``);
    backup[t] = { create: ddl['Create Table'], rows };
    console.log(`   - ${t}: ${rows.length} dong`);
  }
  fs.writeFileSync(backupFile, JSON.stringify(backup, null, 2), 'utf8');

  // 3. Import file .sql
  console.log('[3/3] Import hcmus_an_gi_full.sql...');
  const stmts = splitStatements(fs.readFileSync(SQL_FILE, 'utf8'));
  for (let i = 0; i < stmts.length; i++) {
    try {
      await conn.query(stmts[i]);
    } catch (e) {
      console.error(`\n[LOI] Cau lenh #${i + 1}:\n${stmts[i].slice(0, 300)}...\n-> ${e.message}`);
      await conn.end();
      process.exit(1);
    }
  }
  await conn.query('SET FOREIGN_KEY_CHECKS=1');

  const [[c]] = await conn.query(
    'SELECT (SELECT COUNT(*) FROM places) places, (SELECT COUNT(*) FROM dishes) dishes, (SELECT COUNT(*) FROM place_walk_distance) walk_dist'
  );
  console.log('\nKiem tra:', c, ' (mong doi: places=142, dishes=396, walk_dist=142)');
  console.log('=== XONG ===');
  await conn.end();
})().catch((e) => {
  console.error('\n[LOI]', e.message);
  process.exit(1);
});
