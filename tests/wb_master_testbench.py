# tests/wb_master_testbench.py
# Optimierte Testbench - inkl. QSPI_HELLO_WORLD Test
import sys
from pathlib import Path

# Python-Path Fix
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from utils.wb_helpers import run_single_test
from src.wb_masters.wb_master_rdid import build_wb_master_rdid
from src.wb_masters.wb_master_wren import build_wb_master_wren
from src.wb_masters.wb_master_rdsr1 import build_wb_master_rdsr1
from src.wb_masters.wb_master_pp_read import build_wb_master_pp_read
from src.wb_masters.wb_master_pp import build_wb_master_pp
from src.wb_masters.wb_master_erase import build_wb_master_erase
from src.wb_masters.wb_master_hello_world import build_wb_master_hello_world
from src.wb_masters.wb_master_qspi_on_off import build_wb_master_qspi_on_off
from src.wb_masters.wb_master_qspi_rdid import build_wb_master_qspi_rdid
from src.wb_masters.wb_master_qspi_wren_wrdi import build_wb_master_qspi_wren_wrdi
from src.wb_masters.wb_master_qspi_se import build_wb_master_qspi_se
from src.wb_masters.wb_master_qspi_hello_world import build_wb_master_qspi_hello_world
from src.wb_masters.wb_master_hello_world_irq import build_wb_master_hello_world_irq


# Output-Ordner definieren
OUTPUT_DIR = Path(__file__).parent.parent / "artifacts" / "wb_master_testbench"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

if __name__ == '__main__':


    print("\n" + "="*60)
    print(" WISHBONE MASTER TEST SUITE (Solo Tests)")
    print("="*60)

    
    # ========== Basis-Tests ==========
    print("\n=== RDID-Test ===")
    run_single_test(build_wb_master_rdid, 'RDID', output_dir=OUTPUT_DIR)
    
    print("\n=== WREN-Test ===")
    run_single_test(build_wb_master_wren, 'WREN', output_dir=OUTPUT_DIR)
    
    print("\n=== RDSR1-Test ===")
    run_single_test(build_wb_master_rdsr1, 'RDSR1', output_dir=OUTPUT_DIR)

    print("\n=== PAGE_PROGRAM (0x001000 -> DE AD BE EF) ===")
    run_single_test(
        build_wb_master_pp, 
        'PP',
        write_addr_val=0x001000,
        write_data_vals=(0xDE, 0xAD, 0xBE, 0xEF),
        output_dir=OUTPUT_DIR
    )

    
    # ========== PAGE_PROGRAM + READ (in einem Master) ==========
    print("\n" + "="*60)
    print("📝 PP_READ Test @ 0x001000")
    print("="*60)
    
    print("\n=== PAGE_PROGRAM + READ (0x001000 -> DE AD BE EF) ===")
    run_single_test(
        build_wb_master_pp_read, 
        'PP_READ',
        write_addr_val=0x001000,
        write_data_vals=(0xDE, 0xAD, 0xBE, 0xEF),
        output_dir=OUTPUT_DIR
    )
   
    
    # ========== SECTOR_ERASE ==========
    print("\n" + "="*60)
    print("  SECTOR_ERASE Test @ 0x002000")
    print("="*60)
    
    print("\n=== SECTOR_ERASE (0x002000) ===")
    run_single_test(
        build_wb_master_erase, 
        'ERASE',
        write_addr_val=0x002000,
        output_dir=OUTPUT_DIR
    )
    
    # ========== HELLO WORLD (schreibt + liest in einem Master) ==========
    print("\n" + "="*60)
    print(" HELLO WORLD Test @ 0x005000")
    print("="*60)
    
    print("\n=== HELLO_WORLD (0x005000) ===")
    run_single_test(
        build_wb_master_hello_world, 
        'HELLO_WORLD',
        write_addr_val=0x005000,
        write_data_vals=(0x48, 0x65, 0x6C, 0x6C, 0x6F, 0x20,  # "Hello "
                         0x57, 0x6F, 0x72, 0x6C, 0x64, 0x0A),  # "World\n"
        output_dir=OUTPUT_DIR
    )


    run_single_test(
        build_wb_master_hello_world_irq, 
        'HELLO_WORLD_IRQ',
        write_addr_val=0x005000,
        write_data_vals=(0x48, 0x65, 0x6C, 0x6C, 0x6F, 0x20,  # "Hello "
                         0x57, 0x6F, 0x72, 0x6C, 0x64, 0x0A),  # "World\n"
        output_dir=OUTPUT_DIR,
        max_cycles=3000  # Evtl. mehr Zyklen für WIP-Polling
    )
    
    # ========== QSPI MODE TESTS ==========
    print("\n" + "="*60)
    print(" QSPI MODE TESTS")
    print("="*60)
    
    print("\n=== QSPI Enable/Disable Test ===")
    run_single_test(
        build_wb_master_qspi_on_off,
        'QSPI_ON_OFF',
        output_dir=OUTPUT_DIR
    )
    
    print("\n=== QSPI RDID Test ===")
    run_single_test(
        build_wb_master_qspi_rdid,
        'QSPI_RDID',
        output_dir=OUTPUT_DIR
    )
    
    print("\n=== QSPI WREN/WRDI Test ===")
    run_single_test(
        build_wb_master_qspi_wren_wrdi,
        'QSPI_WREN_WRDI',
        output_dir=OUTPUT_DIR
    )
    
    print("\n=== QSPI SECTOR_ERASE Test ===")
    run_single_test(
        build_wb_master_qspi_se,
        'QSPI_SE',
        write_addr_val=0x003000,
        output_dir=OUTPUT_DIR
    )
    
    # ========== QSPI HELLO WORLD (4× schneller!) ==========
    print("\n" + "="*60)
    print(" QSPI HELLO WORLD Test @ 0x006000")
    print("="*60)
    
    print("\n=== QSPI_HELLO_WORLD (0x006000) ===")
    run_single_test(
        build_wb_master_qspi_hello_world,
        'QSPI_HELLO_WORLD',
        write_addr_val=0x006000,
        write_data_vals=(0x48, 0x65, 0x6C, 0x6C, 0x6F, 0x20,  # "Hello "
                         0x57, 0x6F, 0x72, 0x6C, 0x64, 0x0A),  # "World\n"
        output_dir=OUTPUT_DIR
    )
    
    print("\n" + "="*60)
    print(" Alle Tests abgeschlossen!")
    print("="*60)
    print("\nTest-Übersicht:")
    print("  • Basis-Commands: RDID, WREN, RDSR1")
    print("  • PP_READ @ 0x001000: Schreibt 4 bytes, liest sie zurück")
    print("  • ERASE @ 0x002000: Löscht 4KB Sektor")
    print("  • HELLO_WORLD @ 0x005000: Schreibt 12 bytes (SPI Mode)")
    print("  • QSPI_ON_OFF: QPIEN -> QPIEX Mode-Wechsel")
    print("  • QSPI_RDID: Liest Flash-ID im QSPI Mode (4× schneller)")
    print("  • QSPI_WREN_WRDI: WREN -> WEL=1, WRDI -> WEL=0 im QSPI Mode")
    print("  • QSPI_SE @ 0x003000: Löscht 4KB Sektor im QSPI Mode (4× schneller)")
    print("  • QSPI_HELLO_WORLD @ 0x006000: Schreibt 12 bytes (QSPI Mode - 4× schneller!)")