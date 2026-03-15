"""Shared singleton instances used across routes via import."""

from database import SupabaseDatabase
from utils.bunny import Bunny

db = SupabaseDatabase()
bunny = Bunny()
