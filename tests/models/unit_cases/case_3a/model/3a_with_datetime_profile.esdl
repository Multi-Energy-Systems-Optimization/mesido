<?xml version='1.0' encoding='UTF-8'?>
<esdl:EnergySystem xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:esdl="http://www.tno.nl/esdl" id="b31c9cea-cf4c-4403-864e-0e90a34b72f1" name="3a_with_timeseries_profile" description="" esdlVersion="v2211" version="10">
  <instance xsi:type="esdl:Instance" id="a6350368-fa00-4b9b-81b0-283d35b91de0" name="Untitled Instance">
    <area xsi:type="esdl:Area" id="f280f1c3-8858-4336-906e-c7608b192bf6" name="Untitled Area">
      <asset xsi:type="esdl:HeatStorage" id="4b0cd685-2219-4b02-ad4f-da3bc5453651" capacity="100000000000.0" name="HeatStorage_4b0c" selfDischargeRate="11500.0">
        <costInformation xsi:type="esdl:CostInformation" id="a668decd-5b98-497b-84c7-b4d11f32648c">
          <variableOperationalCosts xsi:type="esdl:SingleValue" value="1.0" id="bc6341c5-c510-43be-8cfc-3cfaa7a2e621">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/MWh" unit="EURO" physicalQuantity="COST" perMultiplier="MEGA" id="9feaf430-fc73-419c-af6d-c3128091f3aa" perUnit="WATTHOUR"/>
          </variableOperationalCosts>
          <investmentCosts xsi:type="esdl:SingleValue" value="1.0" id="f6c38846-7906-4749-a844-b10ad5556aef">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/kW" unit="EURO" physicalQuantity="COST" perMultiplier="KILO" id="cbcbe35a-719d-4cd7-870a-0c2edaca3683" perUnit="WATT"/>
          </investmentCosts>
          <installationCosts xsi:type="esdl:SingleValue" id="1c42a11a-0765-4a57-b03a-d65bb5bda7b2" value="10000.0">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/EUR" unit="EURO" physicalQuantity="COST" id="7eafb8a5-c594-447f-b9a2-787d9159b999"/>
          </installationCosts>
        </costInformation>
        <geometry xsi:type="esdl:Point" CRS="WGS84" lat="51.98322161118308" lon="4.383137226104737"/>
        <port xsi:type="esdl:InPort" name="In" id="efad2169-5f95-4618-98ce-e89860e2897b" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="a7c97b65-6bdd-4a00-b9b7-6c8d214053bd"/>
        <port xsi:type="esdl:OutPort" name="out" id="db555a41-d15b-44fb-b994-f5004eb3bc85" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" connectedTo="776e5a76-57a5-4c03-b361-409ccb548b88"/>
      </asset>
      <asset xsi:type="esdl:Pipe" id="de7364b2-24e6-4ce3-84a3-d6870a9f93bf" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_de73" related="acd16776-5e03-46d5-adc3-6c1f280027bc">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.98443082345643" lon="4.385175704956056"/>
          <point xsi:type="esdl:Point" lat="51.9853294518694" lon="4.3877506256103525"/>
        </geometry>
        <port xsi:type="esdl:InPort" name="In" id="750c4c71-06a5-4137-a540-ac49fd5c8e24" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="1a4a112f-dd25-4438-9741-9cdd34c23e73"/>
        <port xsi:type="esdl:OutPort" name="Out" id="0f61b1e9-cf22-403c-8788-a0b00963dc5f" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="18b90d93-5005-45d0-b558-ece8994d39ae"/>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
      </asset>
      <asset xsi:type="esdl:Pipe" id="2e4292aa-da7d-4e1a-a71f-d0058f06a5ae" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_2e42" related="aee94265-d252-4f7f-bf61-9afdd1c2bc3c">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.984166517550754" lon="4.385282993316651"/>
          <point xsi:type="esdl:Point" lat="51.98429867069855" lon="4.38807249069214"/>
        </geometry>
        <port xsi:type="esdl:InPort" name="In" id="bff4b9c4-d3fc-475f-b57a-15006f7e2841" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="1a4a112f-dd25-4438-9741-9cdd34c23e73"/>
        <port xsi:type="esdl:OutPort" name="Out" id="618a8f33-60c9-4265-83e2-13916fc28e75" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="f5eb43f1-fb71-4d82-97cc-3fb0eb2c209d"/>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
      </asset>
      <asset xsi:type="esdl:Pipe" id="7fab434b-b488-43f2-826e-d9c46c0d1b98" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_7fab" related="9d0308e0-00ed-458a-a2bd-d18cbdd60184">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.98394185630461" lon="4.385218620300294"/>
          <point xsi:type="esdl:Point" lat="51.98346609935764" lon="4.387922286987306"/>
        </geometry>
        <port xsi:type="esdl:InPort" name="In" id="2a5d7b97-a173-4fcf-a317-669761abecde" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="1a4a112f-dd25-4438-9741-9cdd34c23e73"/>
        <port xsi:type="esdl:OutPort" name="Out" id="75895019-b7a1-45c4-8550-8f01bc3a6f2a" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="889db852-2751-425f-ab8c-989ff878acf8"/>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
      </asset>
      <asset xsi:type="esdl:Pipe" id="e53abd80-80fa-416e-9950-94e149bcab8d" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_e53a" related="03bc68c6-cead-40bc-93e2-70838ea463e9">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.984034364013006" lon="4.384467601776124"/>
          <point xsi:type="esdl:Point" lat="51.98350574596288" lon="4.383544921875001"/>
        </geometry>
        <port xsi:type="esdl:InPort" name="In" id="99c1b5b6-f5e5-47dc-a0a8-a4b6ab877a4b" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="1a4a112f-dd25-4438-9741-9cdd34c23e73"/>
        <port xsi:type="esdl:OutPort" name="Out" id="a7c97b65-6bdd-4a00-b9b7-6c8d214053bd" connectedTo="efad2169-5f95-4618-98ce-e89860e2897b" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f"/>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
      </asset>
      <asset xsi:type="esdl:Joint" id="f1a51444-41aa-4b92-a3f5-05ba2d4de379" name="Joint_f1a5">
        <geometry xsi:type="esdl:Point" CRS="WGS84" lat="51.9843184936371" lon="4.384735822677613"/>
        <port xsi:type="esdl:InPort" name="In" id="4dc27c51-a337-402a-9fdb-376aa78b98bf" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f" connectedTo="beb9f479-61b9-48d2-a492-850dedc2826e"/>
        <port xsi:type="esdl:OutPort" name="Out" id="1a4a112f-dd25-4438-9741-9cdd34c23e73" connectedTo="750c4c71-06a5-4137-a540-ac49fd5c8e24 bff4b9c4-d3fc-475f-b57a-15006f7e2841 2a5d7b97-a173-4fcf-a317-669761abecde 99c1b5b6-f5e5-47dc-a0a8-a4b6ab877a4b" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f"/>
      </asset>
      <asset xsi:type="esdl:Joint" id="59de9666-e9f5-4526-a1eb-910f050d3056" name="Joint_f1a5_ret">
        <geometry xsi:type="esdl:Point" CRS="WGS84" lat="51.98410374466893" lon="4.384773373603822"/>
        <port xsi:type="esdl:InPort" name="In" id="c43e1fb4-83c1-4830-afef-828db81160a7" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" connectedTo="2616e85e-2b1a-4ddc-8724-fc7de9173c02 e26af727-64fb-4b86-8b5e-00700334a2a1 613a36f5-a31f-498a-a33d-bfe3c9132ae3 5b87fbb9-44a9-41e1-9088-19561c4c5836"/>
        <port xsi:type="esdl:OutPort" name="Out" id="06a60970-d7d0-4e0f-827c-b3accf4048ae" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" connectedTo="b1476c2d-cb2c-4efe-b854-7435ee1789e8"/>
      </asset>
      <asset xsi:type="esdl:HeatingDemand" id="a3b88fb6-b4a7-4986-8233-32ca05a5df9f" minTemperature="70.0" power="1000000.0" name="HeatingDemand_a3b8">
        <costInformation xsi:type="esdl:CostInformation" id="a668decd-5b98-497b-84c7-b4d11f32648c">
          <variableOperationalCosts xsi:type="esdl:SingleValue" value="1.0" id="bc6341c5-c510-43be-8cfc-3cfaa7a2e621">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/MWh" unit="EURO" physicalQuantity="COST" perMultiplier="MEGA" id="9feaf430-fc73-419c-af6d-c3128091f3aa" perUnit="WATTHOUR"/>
          </variableOperationalCosts>
          <investmentCosts xsi:type="esdl:SingleValue" value="1.0" id="f6c38846-7906-4749-a844-b10ad5556aef">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/kW" unit="EURO" physicalQuantity="COST" perMultiplier="KILO" id="cbcbe35a-719d-4cd7-870a-0c2edaca3683" perUnit="WATT"/>
          </investmentCosts>
          <installationCosts xsi:type="esdl:SingleValue" id="1c42a11a-0765-4a57-b03a-d65bb5bda7b2" value="10000.0">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/EUR" unit="EURO" physicalQuantity="COST" id="7eafb8a5-c594-447f-b9a2-787d9159b999"/>
          </installationCosts>
        </costInformation>
        <geometry xsi:type="esdl:Point" CRS="WGS84" lat="51.98544177915329" lon="4.387986660003663"/>
        <port xsi:type="esdl:InPort" name="In" id="18b90d93-5005-45d0-b558-ece8994d39ae" connectedTo="0f61b1e9-cf22-403c-8788-a0b00963dc5f" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f">
          <profile xsi:type="esdl:DateTimeProfile" name="example_timeseries" profileType="INPUT" id="11cd02c1-a151-46b3-8928-2459a7e6d64c">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitReference" reference="e9405fc8-5e57-4df5-8584-4babee7cdf1b"/>
            <dataSource xsi:type="esdl:DataSource" id="ac30d6c0-6412-4a18-9099-d8e46b3508e1" name="Test" description="This is a input profile for testing" type="DATASET"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T01:00:00.000000+0000" value="0.150"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T02:00:00.000000+0000" value="0.200"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T03:00:00.000000+0000" value="0.250"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T04:00:00.000000+0000" value="0.200"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T05:00:00.000000+0000" value="0.150"/>
          </profile>
        </port>
        <port xsi:type="esdl:OutPort" name="out" id="31ec92fd-18c8-4788-9d6d-b96fab55e6e5" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" connectedTo="5b25d760-cdb5-460e-bde2-283058a4b124"/>
        <KPIs xsi:type="esdl:KPIs" id="da2ac53f-3c9c-46a8-a57c-dddb2d93d5a0"/>
      </asset>
      <asset xsi:type="esdl:HeatingDemand" id="d1217097-9b71-4af9-8d14-df08d3ed1edb" minTemperature="70.0" power="1000000.0" name="HeatingDemand_d121">
        <costInformation xsi:type="esdl:CostInformation" id="a668decd-5b98-497b-84c7-b4d11f32648c">
          <variableOperationalCosts xsi:type="esdl:SingleValue" value="1.0" id="bc6341c5-c510-43be-8cfc-3cfaa7a2e621">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/MWh" unit="EURO" physicalQuantity="COST" perMultiplier="MEGA" id="9feaf430-fc73-419c-af6d-c3128091f3aa" perUnit="WATTHOUR"/>
          </variableOperationalCosts>
          <investmentCosts xsi:type="esdl:SingleValue" value="1.0" id="f6c38846-7906-4749-a844-b10ad5556aef">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/kW" unit="EURO" physicalQuantity="COST" perMultiplier="KILO" id="cbcbe35a-719d-4cd7-870a-0c2edaca3683" perUnit="WATT"/>
          </investmentCosts>
          <installationCosts xsi:type="esdl:SingleValue" id="1c42a11a-0765-4a57-b03a-d65bb5bda7b2" value="10000.0">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" description="COST in EUR/EUR" unit="EURO" physicalQuantity="COST" id="7eafb8a5-c594-447f-b9a2-787d9159b999"/>
          </installationCosts>
        </costInformation>
        <geometry xsi:type="esdl:Point" CRS="WGS84" lat="51.98435813948783" lon="4.3883728981018075"/>
        <port xsi:type="esdl:InPort" name="In" id="f5eb43f1-fb71-4d82-97cc-3fb0eb2c209d" connectedTo="618a8f33-60c9-4265-83e2-13916fc28e75" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f">
          <profile xsi:type="esdl:DateTimeProfile" name="example_timeseries" profileType="INPUT" id="7b4f5c07-9b7f-4153-8b77-339e2ca2f385">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitReference" reference="e9405fc8-5e57-4df5-8584-4babee7cdf1b"/>
            <dataSource xsi:type="esdl:DataSource" id="f6d5923d-ba9a-409d-80a0-26f73b2a574b" name="Test" description="This is a input profile for testing" type="DATASET"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T01:00:00.000000+0000" value="0.150"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T02:00:00.000000+0000" value="0.200"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T03:00:00.000000+0000" value="0.250"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T04:00:00.000000+0000" value="0.200"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T05:00:00.000000+0000" value="0.150"/>
          </profile>
        </port>
        <port xsi:type="esdl:OutPort" name="out" id="8480259e-a24f-406b-a14c-38aac26c6127" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" connectedTo="505a5bf8-8bb4-4615-9274-fb12a8209ff6"/>
      </asset>
      <asset xsi:type="esdl:HeatingDemand" id="208d2055-e5cd-4382-a561-19ddedec4428" minTemperature="70.0" power="1000000.0" name="HeatingDemand_208d">
        <geometry xsi:type="esdl:Point" CRS="WGS84" lat="51.983472707127596" lon="4.388158321380616"/>
        <port xsi:type="esdl:InPort" name="In" id="889db852-2751-425f-ab8c-989ff878acf8" connectedTo="75895019-b7a1-45c4-8550-8f01bc3a6f2a" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f">
          <profile xsi:type="esdl:DateTimeProfile" name="example_timeseries" profileType="INPUT" id="69473309-b5d7-4ea8-9b1a-82bc7a8c1de6">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitReference" reference="e9405fc8-5e57-4df5-8584-4babee7cdf1b"/>
            <dataSource xsi:type="esdl:DataSource" id="d9d86448-7fcb-46b7-9ed3-f307c2d1a0da" name="Test" description="This is a input profile for testing" type="DATASET"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T01:00:00.000000+0000" value="0.150"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T02:00:00.000000+0000" value="0.200"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T03:00:00.000000+0000" value="0.250"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T04:00:00.000000+0000" value="0.200"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T05:00:00.000000+0000" value="0.150"/>
          </profile>
        </port>
        <port xsi:type="esdl:OutPort" name="out" id="1fe139dc-c68d-4ea5-948f-ee0c5df13d1b" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" connectedTo="fc0a7022-4c09-4f5a-8215-aefc9f11d75c"/>
      </asset>
      <asset xsi:type="esdl:Pipe" id="a0c9270c-d9d0-4cd8-9a1b-17567ef62316" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_a0c9" related="450923c5-762d-4166-82db-424c282e0a71">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.98474138090263" lon="4.382675886154176"/>
          <point xsi:type="esdl:Point" lat="51.9842920630504" lon="4.384349584579469"/>
        </geometry>
        <port xsi:type="esdl:InPort" name="In" id="7cec87b6-9928-4cfb-9b7b-fe7b51908911" connectedTo="3d0da09d-4668-4026-99a5-720050c11724" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f"/>
        <port xsi:type="esdl:OutPort" name="Out" id="beb9f479-61b9-48d2-a492-850dedc2826e" connectedTo="4dc27c51-a337-402a-9fdb-376aa78b98bf" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f"/>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
      </asset>
      <asset xsi:type="esdl:Pipe" id="450923c5-762d-4166-82db-424c282e0a71" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_a0c9_ret" related="a0c9270c-d9d0-4cd8-9a1b-17567ef62316">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.9842720630504" lon="4.3843295845794685"/>
          <point xsi:type="esdl:Point" lat="51.984721380902634" lon="4.382655886154176"/>
        </geometry>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
        <port xsi:type="esdl:InPort" name="In" id="b1476c2d-cb2c-4efe-b854-7435ee1789e8" connectedTo="06a60970-d7d0-4e0f-827c-b3accf4048ae" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
        <port xsi:type="esdl:OutPort" name="Out" id="53542379-cead-4b7c-97f5-891e1985a8cc" connectedTo="d8d03271-4d93-47ca-a38c-42e6ef4124f0" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
      </asset>
      <asset xsi:type="esdl:Pipe" id="03bc68c6-cead-40bc-93e2-70838ea463e9" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_e53a_ret" related="e53abd80-80fa-416e-9950-94e149bcab8d">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.98348574596288" lon="4.383524921875001"/>
          <point xsi:type="esdl:Point" lat="51.98401436401301" lon="4.384447601776124"/>
        </geometry>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
        <port xsi:type="esdl:InPort" name="In" id="776e5a76-57a5-4c03-b361-409ccb548b88" connectedTo="db555a41-d15b-44fb-b994-f5004eb3bc85" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
        <port xsi:type="esdl:OutPort" name="Out" id="2616e85e-2b1a-4ddc-8724-fc7de9173c02" connectedTo="c43e1fb4-83c1-4830-afef-828db81160a7" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
      </asset>
      <asset xsi:type="esdl:Pipe" id="9d0308e0-00ed-458a-a2bd-d18cbdd60184" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_7fab_ret" related="7fab434b-b488-43f2-826e-d9c46c0d1b98">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.98344609935764" lon="4.3879022869873054"/>
          <point xsi:type="esdl:Point" lat="51.98392185630461" lon="4.385198620300294"/>
        </geometry>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
        <port xsi:type="esdl:InPort" name="In" id="fc0a7022-4c09-4f5a-8215-aefc9f11d75c" connectedTo="1fe139dc-c68d-4ea5-948f-ee0c5df13d1b" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
        <port xsi:type="esdl:OutPort" name="Out" id="e26af727-64fb-4b86-8b5e-00700334a2a1" connectedTo="c43e1fb4-83c1-4830-afef-828db81160a7" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
      </asset>
      <asset xsi:type="esdl:Pipe" id="aee94265-d252-4f7f-bf61-9afdd1c2bc3c" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_2e42_ret" related="2e4292aa-da7d-4e1a-a71f-d0058f06a5ae">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.98427867069855" lon="4.388052490692139"/>
          <point xsi:type="esdl:Point" lat="51.984146517550755" lon="4.385262993316651"/>
        </geometry>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
        <port xsi:type="esdl:InPort" name="In" id="505a5bf8-8bb4-4615-9274-fb12a8209ff6" connectedTo="8480259e-a24f-406b-a14c-38aac26c6127" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
        <port xsi:type="esdl:OutPort" name="Out" id="613a36f5-a31f-498a-a33d-bfe3c9132ae3" connectedTo="c43e1fb4-83c1-4830-afef-828db81160a7" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
      </asset>
      <asset xsi:type="esdl:Pipe" id="acd16776-5e03-46d5-adc3-6c1f280027bc" length="1000.0" innerDiameter="0.16030000000000003" outerDiameter="0.25" name="Pipe_de73_ret" related="de7364b2-24e6-4ce3-84a3-d6870a9f93bf">
        <geometry xsi:type="esdl:Line" CRS="WGS84">
          <point xsi:type="esdl:Point" lat="51.9853094518694" lon="4.387730625610352"/>
          <point xsi:type="esdl:Point" lat="51.98441082345643" lon="4.3851557049560554"/>
        </geometry>
        <material xsi:type="esdl:CompoundMatter" compoundType="LAYERED">
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.004">
            <matter xsi:type="esdl:Material" id="c4af6ec7-a8da-4412-b4c4-62d3b5c8ecb8" name="steel" thermalConductivity="0.00014862917548188605"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.03725">
            <matter xsi:type="esdl:Material" id="b74a8c0f-9c8a-4a02-8055-c77943b414c1" name="PUR" thermalConductivity="2.1603217928675567"/>
          </component>
          <component xsi:type="esdl:CompoundMatterComponent" layerWidth="0.0036000000000000003">
            <matter xsi:type="esdl:Material" id="aff626e3-66f1-470f-a86d-f1f6adb336cb" name="HDPE" thermalConductivity="0.011627406024262562"/>
          </component>
        </material>
        <port xsi:type="esdl:InPort" name="In" id="5b25d760-cdb5-460e-bde2-283058a4b124" connectedTo="31ec92fd-18c8-4788-9d6d-b96fab55e6e5" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
        <port xsi:type="esdl:OutPort" name="Out" id="5b87fbb9-44a9-41e1-9088-19561c4c5836" connectedTo="c43e1fb4-83c1-4830-afef-828db81160a7" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
      </asset>
      <asset xsi:type="esdl:ResidualHeatSource" name="ResidualHeatSource_5012" description="Example source: WLQ (WarmtelinQ), T_sup&gt;80ºC, cost valid for power 0.5-1000MW" technicalLifetime="15.0" power="10000000.0" id="50127451-079e-4e84-a798-04e440b490dd">
        <costInformation xsi:type="esdl:CostInformation" id="46de8418-c3c3-4959-9ff5-d40ac2aa405e">
          <investmentCosts xsi:type="esdl:SingleValue" id="aeba2f86-5a5b-4310-abff-fe238616a476" value="282.0">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" physicalQuantity="COST" unit="EURO" perMultiplier="KILO" perUnit="WATT" id="e290ef1e-f94d-4b9b-b16b-d37f01259c7d"/>
          </investmentCosts>
          <variableOperationalCosts xsi:type="esdl:SingleValue" id="050e047b-f964-424e-a33b-832e3c9ebb44" value="1.3">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" physicalQuantity="COST" unit="EURO" perMultiplier="MEGA" perUnit="WATTHOUR" id="bb34ed84-01a3-4e5c-95a6-28c72cf6483e"/>
          </variableOperationalCosts>
          <fixedMaintenanceCosts xsi:type="esdl:SingleValue" id="ff320f06-d361-4ec2-93a9-340a01bc67df" value="8.5">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitType" physicalQuantity="COST" unit="EURO" perMultiplier="KILO" perUnit="WATT" perTimeUnit="YEAR" id="cd7b9b32-7cfc-4866-a482-94bc1b8d4fc2"/>
          </fixedMaintenanceCosts>
        </costInformation>
        <constraint xsi:type="esdl:RangedConstraint" id="fde67cab-d8fd-4902-a5ad-e8014b3eabb8" name="maximum power for sizing the asset" attributeReference="power">
          <range xsi:type="esdl:Range" id="232aed66-b01c-4dea-9154-3f2b0e88c962" maxValue="10000000.0"/>
        </constraint>
        <constraint xsi:type="esdl:ProfileConstraint" id="ec599729-4069-4570-85ea-68400ce6bdd7" name="maximum_profile" description="" attributeReference="power">
          <maximum xsi:type="esdl:DateTimeProfile" name="example_timeseries" id="6ebbcb9b-aafa-4890-bda8-0d3f97ea5d17" profileType="INPUT">
            <profileQuantityAndUnit xsi:type="esdl:QuantityAndUnitReference" reference="e9405fc8-5e57-4df5-8584-4babee7cdf1b"/>
            <dataSource xsi:type="esdl:DataSource" id="bbe6d1c3-02c5-4930-9040-ea0e8abae7a4" name="Test" description="This is a input profile for testing" type="DATASET"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T01:00:00.000000+0000" value="0.500"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T02:00:00.000000+0000" value="0.550"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T03:00:00.000000+0000" value="0.600"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T04:00:00.000000+0000" value="0.550"/>
            <element xsi:type="esdl:ProfileElement" from="2019-01-01T05:00:00.000000+0000" value="0.500"/>
          </maximum>
        </constraint>
        <port xsi:type="esdl:InPort" id="d8d03271-4d93-47ca-a38c-42e6ef4124f0" name="In" connectedTo="53542379-cead-4b7c-97f5-891e1985a8cc" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f_ret"/>
        <port xsi:type="esdl:OutPort" id="3d0da09d-4668-4026-99a5-720050c11724" name="Out" connectedTo="7cec87b6-9928-4cfb-9b7b-fe7b51908911" carrier="419b5016-12c9-475a-b46e-9e474b60aa8f"/>
        <geometry xsi:type="esdl:Point" lat="51.98490494223564" lon="4.382168948650361"/>
      </asset>
    </area>
  </instance>
  <energySystemInformation xsi:type="esdl:EnergySystemInformation" id="6a1c2e35-b383-4816-af26-14deb41e6d1d">
    <quantityAndUnits xsi:type="esdl:QuantityAndUnits" id="c7104449-b5eb-49c7-b064-a2a4b16ae6e4">
      <quantityAndUnit xsi:type="esdl:QuantityAndUnitType" id="e9405fc8-5e57-4df5-8584-4babee7cdf1b" description="Power in MW" physicalQuantity="POWER" unit="WATT" multiplier="MEGA"/>
    </quantityAndUnits>
    <carriers xsi:type="esdl:Carriers" id="3a4f662c-eb5e-4e08-8e02-bbf2607faf1c">
      <carrier xsi:type="esdl:HeatCommodity" id="419b5016-12c9-475a-b46e-9e474b60aa8f_ret" name="Heat_ret" returnTemperature="40.0"/>
      <carrier xsi:type="esdl:HeatCommodity" id="419b5016-12c9-475a-b46e-9e474b60aa8f" name="Heat" supplyTemperature="80.0"/>
    </carriers>
  </energySystemInformation>
</esdl:EnergySystem>
