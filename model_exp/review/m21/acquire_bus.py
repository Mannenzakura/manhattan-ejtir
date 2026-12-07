from fetch import query,ThreadPoolExecutor
filters=[
    ("stops_m21.csv","2ucp-7wg5",{"$select":"valid_from,valid_to,route_id,direction_id,direction,stop_id,stop_name,latitude,longitude,revenue_stop,timepoint,boarding,alighting,bundle","$where":"route_id='M21' AND bundle='2024Sep'","$order":"direction_id,stop_id,valid_from,valid_to"}),
    ("shapes_m21.csv","bzwk-3hb4",{"$select":"route_id,direction_id,direction,shape_id,geometry,valid_from,valid_to","$where":"route_id='M21' AND bundle='2024Sep'","$order":"direction_id,shape_id,valid_from,valid_to"}),
    ("clock_m21.csv","udt9-hvjq",{"$select":"route_id,direction,shape_id,trip_type,stop_sequence,stop_id,schedule_time,origin,destination,revenue_stop,timepoint,boarding,alighting,distance_from_start,block_id,bundle","$where":"route_id='M21' AND schedule_date='2024-10-09T00:00:00' AND schedule_time>='2024-10-09T06:00:00' AND schedule_time<'2024-10-09T11:00:00' AND revenue_stop='1'","$order":"direction,block_id,schedule_time,stop_sequence,stop_id"})]
def one(args):
    key,tid,q=args
    rs=query(key,tid,{**q,"$limit":"10000"})
    sizes=query(key[:-4]+"_count.csv",tid,{"$select":"count(*) as n","$where":q["$where"]})
    assert int(sizes[0]["n"])==len(rs)
    print(key,len(rs),flush=True)
if __name__=="__main__":
    list(ThreadPoolExecutor(4).map(one,filters))
