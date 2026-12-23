param([string]$Python="python",[string]$Out="..\dist",[string]$Work="$env:TEMP\wanxiang-build")
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
  if (Test-Path (Join-Path $Out 'StarSea')) { throw 'Choose a new output directory.' }
  $options = @('--windowed','--onedir','--name','StarSea','--workpath',$Work,'--specpath',$Work,'--distpath',$Out,
      '--hidden-import','glcontext.wgl','--hidden-import','moderngl.mgl','--exclude-module','panda3d','--exclude-module','tkinter')
  foreach ($file in @('assets/void.jpg','assets/daylight.jpg','assets/scree.npz','blender/textures/rough_wood_Diffuse.jpg','blender/textures/roof_slates_02_Diffuse.jpg','blender/textures/grass_ground_nor_gl.jpg','blender/textures/rock_face_03_nor_gl.jpg','blender/textures/rock_face_03_Diffuse.jpg','blender/textures/grass_ground_Diffuse.jpg','blender/textures/gravelly_sand_Diffuse.jpg','blender/textures/fir_tree_01_twig_diff.jpg','blender/textures/fir_tree_01_twig_alpha.png')) {
      $source = (Resolve-Path (Join-Path '..' $file)).Path
      $options += @('--add-data',($source+';'+(Split-Path $file -Parent)))
  }
  # Check species skins before shipping. A family fallback can disguise a missing asset.
  & $Python -c "import fauna; assert all((fauna.BAKED/(stem+'.npz')).is_file() for stem in fauna.SKINS.values())"
  if ($LASTEXITCODE -ne 0) { throw 'Missing quadruped skins. Bake blender/herds.py first.' }
  Get-ChildItem (Join-Path '..' 'blender/fauna') -Filter '*.npz' | ForEach-Object {
      $options += @('--add-data',($_.FullName+';blender/fauna'))
  }
  New-Item -ItemType Directory -Force -Path $Work | Out-Null
  $menu = Join-Path $Work 'menu.png'
  $imageName = (-join [char[]](0x4e91,0x6d77,0x4ed9,0x5c45))+'.png'
  Copy-Item -LiteralPath (Join-Path 'previews/v21' $imageName) -Destination $menu
  $options += @('--add-data',((Resolve-Path $menu).Path+';.'))
  $court = Join-Path $Work 'heaven.npz'
  & $Python -c "import sys,heaven,numpy as np; np.savez_compressed(sys.argv[1],**{k+str(i):heaven.model(k=='near',i) for k in ('near','far') for i in range(3)})" $court
  if ($LASTEXITCODE -ne 0) { throw 'Failed to build the celestial precinct' }
  $options += @('--add-data',((Resolve-Path $court).Path+';.'))
  & $Python -m PyInstaller @options main.py
  if ($LASTEXITCODE -ne 0) { throw 'Packaging failed' }
  # PyInstaller can return success even when it skipped a broken local module.
  $manifest = Get-Content -Raw -LiteralPath (Join-Path $Work 'StarSea/PYZ-00.toc')
  foreach ($module in @('game','objmesh','genesis','morph','sweep','dynamics','wishes','foodweb','cultures','weave','institutions','adaptation','skirmish','genealogy','journeys','expedition_view','community_ui','civic','residents','economy','rules','planning','evolution','home','widgets','firmament','territory','heaven','palace','council','simulation','timeline','chronicle','view','intent','landform','advisor','housing','ecology','stream','forest','shaders','fauna','scenery','creation','construct','designer','vision','weather','atmosphere','scree')) {
      if (-not $manifest.Contains("('$module',")) { throw "Missing game module in package: $module" }
  }
  Copy-Item -LiteralPath ../LICENSE,../NOTICE -Destination (Join-Path $Out 'StarSea')
  Copy-Item -LiteralPath ../CREDITS.md -Destination (Join-Path $Out 'StarSea')
  if (Test-Path '../licenses') { Copy-Item -LiteralPath ../licenses -Destination (Join-Path $Out 'StarSea') -Recurse }
  if (Test-Path 'README.md') { Copy-Item -LiteralPath README.md -Destination (Join-Path $Out 'StarSea') }
  if (Test-Path 'CHANGELOG.md') { Copy-Item -LiteralPath CHANGELOG.md -Destination (Join-Path $Out 'StarSea') }
  Get-ChildItem -LiteralPath . -Filter '*.pdf' | Copy-Item -Destination (Join-Path $Out 'StarSea')
  $rulebook = (-join [char[]](0x4e16,0x754c,0x5e95,0x5c42,0x89c4,0x5219))+'.md'
  Copy-Item -LiteralPath $rulebook -Destination (Join-Path $Out 'StarSea')
  $design = (-join [char[]](0x613F,0x666F,0x6F14,0x5316,0x8BBE,0x8BA1))+'.md'
  Copy-Item -LiteralPath $design -Destination (Join-Path $Out 'StarSea')
  Copy-Item -LiteralPath ARCHITECTURE.md -Destination (Join-Path $Out 'StarSea')
  & $Python make_pilgrimage.py (Join-Path $Out 'StarSea/xianxia/saves')
  if ($LASTEXITCODE -ne 0) { throw 'Cultivation timeline generation failed' }
} finally { Pop-Location }
