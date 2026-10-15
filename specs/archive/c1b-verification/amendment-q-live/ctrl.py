import asyncio, sys
sys.path.insert(0,'.')
import scripts.benchmark_animation_publication as b
from hermes_cli.tui import animation_workers as workers
if __name__ == '__main__':
    import multiprocessing.resource_tracker as rt; rt.ensure_running()
    workers.ENGINE_ADAPTERS = b.fixture_adapters()
    r = asyncio.run(b.ordinary_subscriber('dense-gradient',(200,60),'gradient'))
    print(r['applications'], r['suspensions'], r['accepted'], r['reason'])
    