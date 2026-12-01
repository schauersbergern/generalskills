const express = require("express");
const db = require("../db");

const router = express.Router();

router.get("/sitzungen", (req, res) => {
  res.json(db.all("SELECT token, user_id, org_id FROM sessions ORDER BY user_id"));
});

module.exports = router;
