async function fetchLeader(){
  try{
    const res = await fetch('/api/leader');
    const data = await res.json();
    document.getElementById('game-info').textContent = `${data.game_score} — Q${data.quarter} ${data.clock}`;
    document.getElementById('stat-value').textContent = data.current_points;
    document.getElementById('player-name').textContent = data.player_name;
    document.getElementById('probability').textContent = `Prob. to reach ${data.target_total}: ${(data.probability*100).toFixed(1)}%`;
  }catch(e){
    console.error(e);
    document.getElementById('game-info').textContent = 'Unable to load data';
  }
}

window.addEventListener('DOMContentLoaded', ()=>{
  fetchLeader();
  // refresh periodically
  setInterval(fetchLeader, 30_000);
});
